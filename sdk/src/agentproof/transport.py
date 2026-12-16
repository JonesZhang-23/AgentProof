"""Local FIFO, partitioned by receiver and credential identity."""

import hashlib
import json
import random
import sqlite3
import threading
import time
from pathlib import Path

import httpx


class Delivery:
    def __init__(self, endpoint, api_key, spool_path, batch_size, interval, timeout, transport):
        self.http = httpx.Client(
            base_url=endpoint.rstrip("/") + "/api/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
            trust_env=False,
        )
        self.batch_size = max(1, min(batch_size, 100))
        self.interval = max(0.05, interval)
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.condition = threading.Condition()
        self.failure = None
        self.db = None
        self.worker = None
        self.dropped = 0
        partition = hashlib.sha256(f"{endpoint}\0{api_key}".encode()).hexdigest()[:32]
        try:
            base = Path(spool_path or Path.home() / ".agentproof" / "queue")
            base.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.db = sqlite3.connect(
                base / (partition + ".db"), check_same_thread=False, timeout=0.1
            )
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS queue (n INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL)"
            )
            self.worker = threading.Thread(target=self._deliver, name="agentproof", daemon=True)
            self.worker.start()
        except (
            httpx.HTTPError,
            sqlite3.Error,
            ValueError,
            TypeError,
            OSError,
            RuntimeError,
        ) as exc:
            self.failure = type(exc).__name__
            self.db = None

    def request(self, method, path, **kwargs):
        response = self.http.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()

    def append(self, event):
        try:
            with self.condition, self.db:
                if self.stopping.is_set():
                    raise RuntimeError("closed")
                self.db.execute(
                    "INSERT INTO queue(body) VALUES (?)", (json.dumps(event, allow_nan=False),)
                )
                if self.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0] >= self.batch_size:
                    self.wake.set()
                return True
        except (
            httpx.HTTPError,
            sqlite3.Error,
            ValueError,
            TypeError,
            OSError,
            RuntimeError,
        ) as exc:
            self.failure = type(exc).__name__
            self.dropped += 1
            return False

    def _deliver(self):
        attempts = 0
        self.wake.wait(self.interval)
        while not self.stopping.is_set():
            self.wake.clear()
            try:
                with self.condition:
                    rows = self.db.execute(
                        "SELECT n,body FROM queue ORDER BY n LIMIT ?", (self.batch_size,)
                    ).fetchall()
                if not rows:
                    self.wake.wait(self.interval)
                    continue
                # 网络操作在锁外执行，重试沿用持久化的 event_id。
                self.request(
                    "POST", "events", json={"events": [json.loads(body) for _, body in rows]}
                )
                with self.condition:
                    with self.db:
                        self.db.executemany("DELETE FROM queue WHERE n=?", [(n,) for n, _ in rows])
                    self.failure = None
                    self.condition.notify_all()
                attempts = 0
            except (
                httpx.HTTPError,
                sqlite3.Error,
                ValueError,
                TypeError,
                OSError,
                RuntimeError,
            ) as exc:
                self.failure = type(exc).__name__
                attempts = min(8, attempts + 1)
                self.stopping.wait(min(30, self.interval * 2**attempts) * random.uniform(0.75, 1))

    def flush(self, timeout=5):
        deadline = time.monotonic() + timeout
        try:
            with self.condition:
                target = self.db.execute("SELECT max(n) FROM queue").fetchone()[0]
                self.wake.set()
                while (
                    target
                    and self.db.execute(
                        "SELECT 1 FROM queue WHERE n<=? LIMIT 1", (target,)
                    ).fetchone()
                ):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    self.condition.wait(min(remaining, 0.2))
                return not self.dropped
        except (sqlite3.Error, AttributeError, TypeError):
            return False

    def close(self, timeout=5):
        ok = self.flush(timeout)
        self.stopping.set()
        self.wake.set()
        if self.worker and self.worker.ident:
            self.worker.join(timeout)
            if self.worker.is_alive():
                return False
        if self.db is not None:
            self.db.close()
        self.http.close()
        return ok

"""Generate and reuse isolated Compose secrets without editing .env."""

import json
import os
from pathlib import Path
import secrets
import subprocess


def main():
    root = Path(__file__).resolve().parents[1]
    path = root / ".local" / "compose-secrets.json"
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(
                {
                    name: secrets.token_urlsafe(36)
                    for name in ("MYSQL_ROOT_PASSWORD", "MYSQL_PASSWORD", "JWT_SECRET")
                },
                file,
            )
    env = os.environ | json.loads(path.read_text()) | {"AUDIT_MODE": "demo"}
    subprocess.run(
        ["docker", "compose", "--progress", "plain", "up", "-d", "--build"],
        cwd=root,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()

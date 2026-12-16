import os, secrets, hashlib, time, asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated
import jwt
from argon2 import PasswordHasher
from fastapi import Depends, Request, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import session
from app.models import User, Session, Project, Member, Key, Log

DBDep = Annotated[AsyncSession, Depends(session)]
secret = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)
if len(secret) < 32:
    raise RuntimeError("JWT_SECRET too short")
passwords = PasswordHasher()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def need(ok, code=403, message="Forbidden"):
    if not ok:
        raise HTTPException(code, message)


def public(row):
    def value(v):
        if isinstance(v, datetime):
            return v.isoformat() + "Z"
        if isinstance(v, Decimal):
            return float(v)
        return v

    return {
        c.key: value(getattr(row, c.key))
        for c in row.__table__.columns
        if c.key not in {"password_hash", "digest", "binding", "refresh", "next_batch", "bundle"}
    }


def issue(user, s):
    def token(kind, ttl):
        return jwt.encode(
            dict(
                sub=user.id,
                sid=s.id,
                typ=kind,
                exp=int(time.time()) + ttl,
                jti=secrets.token_hex(16),
            ),
            secret,
            algorithm="HS256",
        )

    refresh = token("refresh", 604800)
    s.refresh = digest(refresh)
    return dict(access_token=token("access", 900), refresh_token=refresh, user=public(user))


async def decode(db, raw, kind="access"):
    try:
        data = jwt.decode(raw, secret, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")
    need(data["typ"] == kind, 401)
    q = select(Session).filter_by(id=data["sid"], active=True, user_id=data["sub"])
    s = await db.scalar(q.with_for_update() if kind == "refresh" else q)
    need(s and (kind != "refresh" or secrets.compare_digest(s.refresh, digest(raw))), 401)
    return s


def bearer(request: Request):
    auth = request.headers.get("authorization", "")
    need(auth.startswith("Bearer "), 401, "Authentication required")
    return auth[7:]


async def login_session(db: DBDep, raw: Annotated[str, Depends(bearer)]):
    return await decode(db, raw)


Login = Annotated[Session, Depends(login_session)]


@dataclass
class Actor:
    id: str
    pid: str
    role: str
    scopes: set

    def check(self, scope):
        need(scope in self.scopes)


async def identity(request: Request, db: DBDep, raw: Annotated[str, Depends(bearer)]):
    pid = request.headers.get("x-project-id")
    if raw.startswith("ap_"):
        key = await db.scalar(select(Key).filter_by(digest=digest(raw), revoked=False))
        need(key, 401)
        need(not pid or pid == key.project_id)
        actor = Actor(key.id, key.project_id, "key", set(key.scopes))
    else:
        s = await decode(db, raw)
        m = await db.scalar(select(Member).filter_by(project_id=pid, user_id=s.user_id))
        need(m)
        scopes = {
            "admin": {"admin", "manage", "read", "write", "control", "audit"},
            "developer": {"read", "write", "control", "audit", "manage"},
            "auditor": {"read", "audit"},
        }
        actor = Actor(s.user_id, pid, m.role, scopes[m.role])
    project = await db.get(Project, actor.pid)
    need(project and not project.archived)
    return actor


Auth = Annotated[Actor, Depends(identity)]


async def owned(db, cls, a, id, scope="read", lock=False):
    a.check(scope)
    q = select(cls).filter_by(project_id=a.pid, id=id)
    row = await db.scalar(q.with_for_update() if lock else q)
    need(row, 404, "Not found")
    return row


async def save(db, a, action, subject):
    db.add(Log(actor=a.id, project_id=a.pid, action=action, subject=str(subject)))
    await db.commit()

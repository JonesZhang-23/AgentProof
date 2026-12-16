from typing import Literal
import asyncio, secrets
from string import ascii_letters, digits, punctuation
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import select
from argon2.exceptions import VerificationError
from app.core.security import (
    Auth,
    Login,
    Actor,
    DBDep,
    decode,
    bearer,
    need,
    passwords,
    public,
    issue,
    save,
    digest,
    owned,
)
from app.models import User, Session, Member, Project, Key, Log, uid

router = APIRouter()


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class Registration(Credentials):
    password: str = Field(min_length=8, max_length=20)


async def grant(user, db):
    s = Session(id=uid(), user_id=user.id)
    db.add(s)
    data = issue(user, s)
    db.add(Log(actor=user.id, action="login", subject=s.id))
    await db.commit()
    return data


@router.post("/auth/register")
async def register(body: Registration, db: DBDep):
    characters = set(body.password)
    groups = (set(ascii_letters), set(digits), set(punctuation))
    need(
        characters <= set.union(*groups) and sum(bool(characters & group) for group in groups) >= 2,
        422,
        "Invalid password format",
    )
    user = User(
        email=body.email.lower(),
        password_hash=await asyncio.to_thread(passwords.hash, body.password),
    )
    db.add(user)
    await db.flush()
    return await grant(user, db)


@router.post("/auth/login")
async def login(body: Credentials, db: DBDep):
    user = await db.scalar(select(User).filter_by(email=body.email.lower()))
    need(user, 401, "Invalid credentials")
    try:
        await asyncio.to_thread(passwords.verify, user.password_hash, body.password)
    except VerificationError:
        need(False, 401, "Invalid credentials")
    return await grant(user, db)


class Refresh(BaseModel):
    refresh_token: str


@router.post("/auth/refresh")
async def renew(body: Refresh, db: DBDep):
    s = await decode(db, body.refresh_token, "refresh")
    result = issue(await db.get(User, s.user_id), s)
    await db.commit()
    return result


@router.post("/auth/logout")
async def logout(s: Login, db: DBDep):
    s.active = False
    await db.commit()
    return {"active": False}


@router.get("/me")
async def me(a: Auth):
    return dict(project_id=a.pid, user_id=a.id, role=a.role, scopes=sorted(a.scopes))


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=4000)


class Edit(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    description: str | None = Field(None, max_length=4000)
    archived: bool | None = None


@router.get("/projects")
async def projects(db: DBDep, raw: str = Depends(bearer)):
    if raw.startswith("ap_"):
        k = await db.scalar(select(Key).filter_by(digest=digest(raw), revoked=False))
        need(k and "read" in k.scopes, 401)
        p = await db.get(Project, k.project_id)
        return [] if p.archived else [dict(public(p), role="key")]
    s = await decode(db, raw)
    return [
        dict(public(p), role=role)
        for p, role in await db.execute(
            select(Project, Member.role).join(Member).filter(Member.user_id == s.user_id)
        )
    ]


@router.post("/projects")
async def create(body: ProjectIn, s: Login, db: DBDep):
    p = Project(**body.model_dump())
    db.add(p)
    await db.flush()
    db.add(Member(user_id=s.user_id, project_id=p.id, role="admin"))
    await save(db, Actor(s.user_id, p.id, "admin", set()), "create", p.id)
    return dict(public(p), role="admin")


@router.patch("/projects/{id}")
async def edit(id: str, body: Edit, s: Login, db: DBDep):
    need(await db.scalar(select(Member).filter_by(user_id=s.user_id, project_id=id, role="admin")))
    p = await db.get(Project, id)
    for key, v in body.model_dump(exclude_none=True).items():
        setattr(p, key, v)
    await save(db, Actor(s.user_id, p.id, "admin", set()), "edit", id)
    return dict(public(p), role="admin")


class Invite(BaseModel):
    email: EmailStr
    role: Literal["admin", "developer", "auditor"]


@router.get("/members")
async def members(db: DBDep, a: Auth):
    need(a.role != "key")
    return [
        dict(public(m), email=email)
        for m, email in await db.execute(
            select(Member, User.email).join(User).filter(Member.project_id == a.pid)
        )
    ]


@router.post("/members")
async def invite(body: Invite, db: DBDep, a: Auth):
    a.check("admin")
    user = await db.scalar(select(User).filter_by(email=body.email.lower()))
    need(user, 404, "Unknown account")
    need(user.id != a.id)
    m = await db.scalar(select(Member).filter_by(user_id=user.id, project_id=a.pid)) or Member(
        project_id=a.pid, user_id=user.id
    )
    m.role = body.role
    db.add(m)
    await save(db, a, "member", user.id)
    return dict(public(m), email=user.email)


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[Literal["read", "write", "control", "audit"]] = Field(min_length=1)


@router.get("/keys")
async def keys(db: DBDep, a: Auth):
    a.check("manage")
    return [public(k) for k in await db.scalars(select(Key).filter_by(project_id=a.pid))]


@router.post("/keys")
async def create_key(body: KeyIn, a: Auth, db: DBDep):
    a.check("manage")
    raw = "ap_" + secrets.token_urlsafe(32)
    k = Key(
        project_id=a.pid, name=body.name, digest=digest(raw), prefix=raw[:10], scopes=body.scopes
    )
    db.add(k)
    await db.flush()
    await save(db, a, "key.create", k.id)
    return dict(public(k), key=raw)


@router.post("/keys/{id}/{action}")
async def revoke(id: str, action: Literal["rotate", "revoke"], db: DBDep, a: Auth):
    k = await owned(db, Key, a, id, "manage", True)
    need(not k.revoked, 409, "Already revoked")
    k.revoked = True
    db.add(Log(actor=a.id, project_id=a.pid, action="key." + action, subject=id))
    if action == "rotate":
        return await create_key(KeyIn(name=k.name, scopes=k.scopes), a, db)
    await db.commit()
    return public(k)


@router.get("/logs")
async def logs(a: Auth, db: DBDep):
    a.check("admin")
    return [
        public(r)
        for r in await db.scalars(
            select(Log).filter_by(project_id=a.pid).order_by(Log.created_at.desc()).limit(200)
        )
    ]

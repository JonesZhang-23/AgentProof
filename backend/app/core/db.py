import os
import ssl
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from redis.asyncio import Redis
from app.models import Base

url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///.local/dev.db")
connect_args = {}
if ca := os.getenv("AGENTPROOF_MYSQL_CA"):
    context = ssl.create_default_context(cafile=ca)
    connect_args["ssl"] = context
engine = create_async_engine(
    url,
    pool_pre_ping=True,
    connect_args=connect_args,
    **(
        {"pool_size": 10, "max_overflow": 10, "pool_recycle": 1200}
        if url.startswith("mysql")
        else {}
    ),
)
DB = async_sessionmaker(engine, expire_on_commit=False)
cache = (
    Redis.from_url(
        os.environ["REDIS_URL"], decode_responses=True, socket_connect_timeout=1, socket_timeout=2
    )
    if os.getenv("REDIS_URL")
    else None
)


async def session():
    async with DB() as db:
        yield db


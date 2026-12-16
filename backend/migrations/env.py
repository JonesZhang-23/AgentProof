import asyncio
from alembic import context
from app.core.db import Base,engine
def apply(conn):
    context.configure(connection=conn,target_metadata=Base.metadata,compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
async def migrate():
    async with engine.connect() as conn:
        await conn.run_sync(apply)
    await engine.dispose()
asyncio.run(migrate())

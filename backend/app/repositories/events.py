from sqlalchemy import select
from app.models import Event


async def records(db, pid, tid):
    return list(
        await db.scalars(
            select(Event.payload).filter_by(project_id=pid, trace_id=tid).order_by(Event.sequence)
        )
    )

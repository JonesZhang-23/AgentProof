import asyncio, json
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.core.security import Auth, DBDep, owned, public
from app.models import Report
from app.api.controls import latest

router = APIRouter()


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    trace_id: str | None = None
    session_id: str | None = None


@router.post("/audit")
async def ask(body: Ask, a: Auth, db: DBDep, request: Request):
    a.check("audit")
    from app.agents import run

    return await run(body, a, db, request.headers["authorization"])


@router.get("/audit/stream")
async def stream(
    question: str,
    a: Auth,
    db: DBDep,
    request: Request,
    trace_id: str | None = None,
    session_id: str | None = None,
):
    a.check("audit")
    from app.agents import run

    body = Ask(question=question, trace_id=trace_id or None, session_id=session_id or None)
    queue = asyncio.Queue()

    async def work():
        try:
            await queue.put(
                {"report": await run(body, a, db, request.headers["authorization"], queue)}
            )
        except Exception as exc:
            await queue.put({"error": str(getattr(exc, "detail", "Audit failed"))})
        finally:
            await queue.put(None)

    async def generate():
        task = asyncio.create_task(work())
        try:
            while (msg := await queue.get()) is not None:
                yield "data: " + json.dumps(msg, ensure_ascii=False) + "\n\n"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@router.get("/reports")
async def reports(a: Auth, db: DBDep):
    return await latest(db, a, Report)


@router.get("/reports/{id}/export")
async def export(id: str, a: Auth, db: DBDep, format: str = "json"):
    from app.services.report import render

    return await asyncio.to_thread(render, public(await owned(db, Report, a, id)), format)

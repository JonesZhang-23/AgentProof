from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from app.api import accounts
from app.core.db import cache
from redis.exceptions import RedisError
import structlog, time
from app.observability import tracer

app = FastAPI(title="AgentProof", version="0.1.0")
log = structlog.get_logger()


@app.middleware("http")
async def monitor(request: Request, call_next):
    start = time.monotonic()
    if cache:
        try:
            auth = request.url.path.startswith("/api/auth/")
            key = f"rate:{request.client.host}:{auth}:{int(time.time() / 60)}"
            count = await cache.incr(key)
            if count == 1:
                await cache.expire(key, 65)
            if count > (60 if auth else 12000):
                return JSONResponse({"detail": "Rate limit"}, 429)
        except RedisError:
            log.warning("cache_unavailable")
    with tracer.start_as_current_span(request.method) as span:
        response = await call_next(request)
        span.set_attribute("http.response.status_code", response.status_code)
        span.set_attribute("http.route", getattr(request.scope.get("route"), "path", "unknown"))
    log.info(
        "request",
        route=getattr(request.scope.get("route"), "path", "unknown"),
        status=response.status_code,
        ms=int((time.monotonic() - start) * 1000),
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    if request.url.path in {"/api/auth/login", "/api/auth/register"}:
        fields = {e["loc"][-1] for e in exc.errors() if e["loc"]}
        for field in ("email", "password"):
            if field in fields:
                return JSONResponse({"detail": f"Invalid {field} format"}, 422)
    return JSONResponse(
        {"detail": "Invalid request", "fields": [str(e["loc"]) for e in exc.errors()]}, 422
    )


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "Duplicate or conflicting record"}, 409)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(accounts.router, prefix="/api")
from app.api import traces

app.include_router(traces.router, prefix="/api")
from app import workers

app.include_router(workers.router, prefix="/api")
from app.api import controls

app.include_router(controls.router, prefix="/api")
from app.api import audit

app.include_router(audit.router, prefix="/api")

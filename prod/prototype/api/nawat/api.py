"""Nawat API (architecture Section C, interface I1). Every write is one database transaction.

    uvicorn nawat.api:app

This module only assembles the application: the endpoints live in nawat.routes, one module per
area, and are all served under /v1. It adds a request ID to every request and log line, logs each
request with its duration, and turns unexpected errors into a JSON 500 that names the request ID
instead of a stack trace.
"""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import logs, metrics
from .db import apply_schema, close_pool, pool
from .routes import assessments, auth, catalog, initiatives, releases, replay, review
from .seed import seed
from .snapshot import snapshot

log = logging.getLogger("nawat.api")


@asynccontextmanager
async def lifespan(_app):
    logs.setup()
    apply_schema()
    with pool().connection() as c:
        seed(c)
    snapshot()  # load and index the profiles once
    metrics.register()
    log.info("API ready")
    yield
    close_pool()


app = FastAPI(title="Nawat API", version="1.0", docs_url="/v1/docs", openapi_url="/v1/openapi.json", lifespan=lifespan)
for module in (auth, catalog, initiatives, assessments, replay, review, releases):
    app.include_router(module.router, prefix="/v1")


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Give each request an ID (kept if the caller sent X-Request-ID), log it, and return it."""
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    request.state.request_id = rid
    token = logs.request_id.set(rid)
    t0 = time.monotonic()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        route = getattr(request.scope.get("route"), "path", "unmatched")
        metrics.record_request(request.method, route, response.status_code, time.monotonic() - t0)
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": int((time.monotonic() - t0) * 1000),
            },
        )
    finally:
        logs.request_id.reset(token)
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Anything not raised on purpose as an HTTPException: log it in full, show the caller only the ID."""
    rid = getattr(request.state, "request_id", "-")
    log.exception("unexpected error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        headers={"X-Request-ID": rid},
        content={"detail": f"Something went wrong on our side (request {rid}). It has been logged."},
    )


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    """Prometheus scrape endpoint. Not under /v1, so the web proxy never exposes it."""
    body, content_type = metrics.render()
    return Response(body, media_type=content_type)

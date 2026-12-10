import asyncio
import hashlib
import importlib.util
import os
import secrets
import time
from contextlib import asynccontextmanager

import urllib3
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field, ValidationError
from starlette.datastructures import UploadFile

from . import config as cfg
from .recipe import Recipe, Spec
from .remote import fetch
from .store import Conflict, Full, Store
from .workers import Supervisor, log


class RemoteRequest(Spec):
    source: str = Field(max_length=8192)
    background: str | None = Field(default=None, max_length=8192)
    recipe: Recipe


@asynccontextmanager
async def lifespan(app):
    store = Store(cfg.root())
    app.state.store = store
    app.state.keys = [
        x.strip()
        for x in os.environ.get("PIXMELD_API_KEYS", "").split(",")
        if x.strip()
    ]
    app.state.ingress = asyncio.Semaphore(cfg.integer("INGRESS", 8))
    app.state.workers = Supervisor(store)
    await app.state.workers.start()
    try:
        yield
    finally:
        await app.state.workers.stop()


app = FastAPI(
    title="PixMeld",
    version="0.1.0",
    license_info={"name": "GNU AGPLv3", "identifier": "AGPL-3.0-only"},
    lifespan=lifespan,
)


@app.middleware("http")
async def access(request, call_next):
    start = time.monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    log(
        "request",
        method=request.method,
        path=getattr(route, "path", "unknown"),
        status=response.status_code,
        seconds=round(time.monotonic() - start, 4),
    )
    return response


def owner(request: Request, authorization: str = Header(default="")):
    if not request.app.state.keys:
        return "local"
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not any(
        secrets.compare_digest(key.encode(), k.encode()) for k in request.app.state.keys
    ):
        raise HTTPException(
            401, "valid bearer key required", headers={"WWW-Authenticate": "Bearer"}
        )
    return hashlib.sha256(key.encode()).hexdigest()


@app.get("/health")
def health():
    return {"status": "alive"}


@app.get("/ready")
def ready(request: Request):
    state = request.app.state
    with state.store.connect() as db:
        db.execute("SELECT 1")
    healthy = not state.workers.task.done() and all(
        p.is_alive() and stamp.value >= 0 for _, p, stamp in state.workers.slots
    )
    return JSONResponse(
        {
            "ready": healthy,
            "model_provisioned": cfg.model_path().is_file()
            and importlib.util.find_spec("onnxruntime") is not None,
        },
        status_code=200 if healthy else 503,
    )


@app.get("/metrics", dependencies=[Depends(owner)])
def metrics(request: Request):
    return {
        "timestamp": time.time(),
        "jobs": request.app.state.store.stats(),
        "render_totals": request.app.state.store.totals(),
        "workers": request.app.state.workers.memory(),
    }


@app.get("/v1/recipe-schema")
def schema():
    return Recipe.model_json_schema()


@app.get("/source")
def source():
    return {
        "source": os.getenv("PIXMELD_SOURCE_URL", "https://github.com/tar1na/pixmeld"),
        "license": "AGPL-3.0-only",
    }


async def parse(request):
    content_type = request.headers.get("content-type", "").split(";")[0]
    limit = 65536 if content_type == "application/json" else cfg.MAX_BYTES * 2 + 131072
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "request exceeds byte limit")
        raw.extend(chunk)
    try:
        if content_type == "application/json":
            payload = RemoteRequest.model_validate_json(raw)
            data = await asyncio.to_thread(fetch, payload.source)
            bg = (
                await asyncio.to_thread(fetch, payload.background)
                if payload.background
                else None
            )
            return payload.recipe, data, bg
        if content_type != "multipart/form-data":
            raise HTTPException(415, "use multipart/form-data or application/json")

        async def receive():
            return {"type": "http.request", "body": bytes(raw), "more_body": False}

        async with Request(request.scope, receive).form(
            max_files=2, max_fields=1, max_part_size=65536
        ) as form:
            if not isinstance(form.get("recipe"), str) or not isinstance(
                form.get("file"), UploadFile
            ):
                raise HTTPException(422, "multipart requires recipe and file")
            recipe = Recipe.model_validate_json(form["recipe"])
            bg = form.get("background")
            if bg is not None and not isinstance(bg, UploadFile):
                raise HTTPException(422, "background must be an image file")
            if any(
                f.size is None or f.size > cfg.MAX_BYTES
                for f in (form["file"], bg)
                if f is not None
            ):
                raise HTTPException(413, "image exceeds byte limit")
            return recipe, await form["file"].read(), await bg.read() if bg else None
    except ValidationError as exc:
        raise HTTPException(
            422, [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
        ) from exc
    except (OSError, ValueError, urllib3.exceptions.HTTPError) as exc:
        raise HTTPException(422, "invalid request or unavailable remote asset") from exc


def status(row):
    base = f"/v1/jobs/{row['id']}"
    return {
        "id": row["id"],
        "state": row["status"],
        "status_url": base,
        "result_url": base + "/result" if row["status"] == "succeeded" else None,
        "error": row["error"],
    }


async def submit(request, who, idem):
    if idem is not None and not 1 <= len(idem) <= 200:
        raise HTTPException(422, "invalid Idempotency-Key length")
    permits = request.app.state.ingress
    if permits.locked():
        raise HTTPException(429, "busy receiving images", headers={"Retry-After": "1"})
    async with permits:
        recipe, data, bg = await parse(request)
        if not data:
            raise HTTPException(422, "empty image")
        try:
            return await asyncio.to_thread(
                request.app.state.store.submit, who, idem, recipe, data, bg
            )
        except Full as exc:
            raise HTTPException(
                429, "queue is full", headers={"Retry-After": "1"}
            ) from exc
        except Conflict as exc:
            raise HTTPException(
                409, "idempotency key already used for a different request"
            ) from exc


def jobrow(store, key, who):
    row = store.get(key, who)
    if row is None:
        raise HTTPException(404, "job does not exist or has expired")
    return row


def result(store, row):
    if row["status"] == "failed":
        raise HTTPException(row["code"], row["error"])
    if row["status"] != "succeeded":
        raise HTTPException(409, "result is pending", headers={"Retry-After": "1"})
    name = row["result"]
    try:
        data = (store.files / row["id"] / name).read_bytes()
    except FileNotFoundError as e:
        raise HTTPException(404, "result expired") from e
    return Response(
        data,
        media_type="image/" + name.split(".")[-1],
        headers={
            "Content-Disposition": f'inline; filename="{name}"',
            "Cache-Control": "private, no-store",
        },
    )


body = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file", "recipe"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "background": {"type": "string", "format": "binary"},
                        "recipe": {
                            "type": "string",
                            "description": "JSON recipe. See /v1/recipe-schema.",
                        },
                    },
                }
            },
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["source", "recipe"],
                    "properties": {
                        "source": {"type": "string", "format": "uri"},
                        "background": {"type": "string", "format": "uri"},
                        "recipe": {
                            "type": "object",
                            "description": "See /v1/recipe-schema.",
                        },
                    },
                }
            },
        },
    }
}


@app.post("/v1/jobs", status_code=202, openapi_extra=body)
async def jobs(
    request: Request,
    who: str = Depends(owner),
    idempotency_key: str | None = Header(default=None),
):
    key = await submit(request, who, idempotency_key)
    row = await asyncio.to_thread(jobrow, request.app.state.store, key, who)
    return JSONResponse(
        status(row), status_code=202, headers={"Location": f"/v1/jobs/{key}"}
    )


@app.get("/v1/jobs/{key}")
def job(key: str, request: Request, who: str = Depends(owner)):
    return status(jobrow(request.app.state.store, key, who))


@app.get("/v1/jobs/{key}/result")
def job_result(key: str, request: Request, who: str = Depends(owner)):
    store = request.app.state.store
    return result(store, jobrow(store, key, who))


@app.post(
    "/v1/render",
    openapi_extra=body,
    response_class=Response,
    responses={
        200: {"content": {f"image/{fmt}": {} for fmt in ("png", "jpeg", "webp", "gif")}}
    },
)
async def sync_render(request: Request, who: str = Depends(owner)):
    store = request.app.state.store
    key = await submit(request, who, None)
    deadline = time.monotonic() + cfg.TIMEOUT + 10
    try:
        while time.monotonic() < deadline:
            row = await asyncio.to_thread(jobrow, store, key, who)
            if row["status"] in ("succeeded", "failed"):
                return await asyncio.to_thread(result, store, row)
            if await request.is_disconnected():
                raise HTTPException(408, "client disconnected")
            await asyncio.sleep(0.025)
        raise HTTPException(
            503, "render timed out; submit as a job", headers={"Retry-After": "1"}
        )
    finally:
        await asyncio.to_thread(store.remove, key, who)

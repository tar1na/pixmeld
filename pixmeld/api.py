import asyncio
import hashlib
import importlib.util
import os
import secrets
import time
from contextlib import asynccontextmanager
from importlib.metadata import version

import urllib3
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from . import config as cfg
from .contract import BINARY, BODY, JobStatus, RemoteRequest, errors, install_contract
from .endpoints import TASKS, Task
from .model_files import inspect_model
from .preflight import check as deployment_check
from .recipe import Output, Recipe
from .remote import fetch
from .store import Conflict, Full, Store
from .workers import Supervisor, log


@asynccontextmanager
async def lifespan(app):
    app.state.keys = deployment_check()
    store = Store(cfg.root())
    app.state.store = store
    app.state.ingress = asyncio.Semaphore(cfg.integer("INGRESS", 8))
    app.state.workers = Supervisor(store)
    await app.state.workers.start()
    try:
        yield
    finally:
        await app.state.workers.stop()


app = FastAPI(
    title="PixMeld",
    version=version("pixmeld"),
    license_info={"name": "GNU AGPLv3", "identifier": "AGPL-3.0-only"},
    lifespan=lifespan,
)


origins = [
    o.strip() for o in os.getenv("PIXMELD_CORS_ORIGINS", "").split(",") if o.strip()
]
if origins:
    if "*" in origins:
        raise ValueError("use explicit PIXMELD_CORS_ORIGINS")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Idempotency-Key", "Content-Type"],
        expose_headers=["Retry-After", "Location", "Content-Disposition"],
    )
bearer = HTTPBearer(auto_error=False)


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


def owner(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    if not request.app.state.keys:
        return "local"
    key = credentials.credentials if credentials else ""
    if not credentials or not any(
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
    runtime_available = importlib.util.find_spec("onnxruntime") is not None
    files = {p: inspect_model(p) for p in cfg.MODELS}
    models = {p: runtime_available and info["verified"] for p, info in files.items()}
    return JSONResponse(
        {
            "ready": healthy,
            "models": models,
            "model_provisioned": models["fast"],
            "model_files": files,
            "inference_runtime_available": runtime_available,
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
    revision = os.getenv("PIXMELD_REVISION") or cfg.BUILD_REVISION
    repository = "https://github.com/tar1na/pixmeld"
    pinned = (
        f"{repository}/archive/{revision}.tar.gz"
        if len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
        else repository
    )
    return {
        "source": os.getenv("PIXMELD_SOURCE_URL") or pinned,
        "license": "AGPL-3.0-only",
    }


async def parse(request, task: Task | None = None):
    content_type = request.headers.get("content-type", "").split(";")[0]
    limit = 65536 if content_type == "application/json" else cfg.MAX_BYTES * 2 + 131072
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "request exceeds byte limit")
        raw.extend(chunk)
    try:
        if content_type == "application/json":
            payload = (task.remote if task else RemoteRequest).model_validate_json(raw)
            recipe = (
                Recipe(operations=[payload.options], output=payload.output)
                if task
                else payload.recipe
            )
            data = await asyncio.to_thread(fetch, payload.source)
            bg = (
                await asyncio.to_thread(fetch, payload.background)
                if payload.background
                else None
            )
            return recipe, data, bg
        if content_type != "multipart/form-data":
            raise HTTPException(415, "use multipart/form-data or application/json")

        async def receive():
            return {"type": "http.request", "body": bytes(raw), "more_body": False}

        async with Request(request.scope, receive).form(
            max_files=2, max_fields=2 if task else 1, max_part_size=65536
        ) as form:
            if not isinstance(form.get("file"), UploadFile):
                raise HTTPException(422, "multipart requires an image file")
            if task:
                if set(form.keys()) - {"file", "background", "options", "output"}:
                    raise HTTPException(
                        422, "expected only file, background, options and output"
                    )
                options = form.get("options")
                output = form.get("output")
                if options is None and task.required:
                    raise HTTPException(422, "options are required for this endpoint")
                if any(
                    value is not None and not isinstance(value, str)
                    for value in (options, output)
                ):
                    raise HTTPException(422, "options and output must be JSON text")
                recipe = Recipe(
                    operations=[
                        task.options.model_validate_json(
                            options if options is not None else "{}"
                        )
                    ],
                    output=Output.model_validate_json(
                        output if output is not None else "{}"
                    ),
                )
            else:
                if not isinstance(form.get("recipe"), str):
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


def status(row) -> JobStatus:
    base = f"/v1/jobs/{row['id']}"
    return JobStatus(
        id=row["id"],
        state=row["status"],
        status_url=base,
        result_url=base + "/result" if row["status"] == "succeeded" else None,
        error=row["error"],
    )


async def submit(request, who, idem, task=None):
    if idem is not None and not 1 <= len(idem) <= 200:
        raise HTTPException(422, "invalid Idempotency-Key length")
    permits = request.app.state.ingress
    if permits.locked():
        raise HTTPException(429, "busy receiving images", headers={"Retry-After": "1"})
    async with permits:
        recipe, data, bg = await parse(request, task)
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


@app.post(
    "/v1/jobs",
    status_code=202,
    response_model=JobStatus,
    openapi_extra=BODY,
    responses=errors(400, 401, 409, 413, 415, 422, 429)
    | {202: {"headers": {"Location": {"schema": {"type": "string"}}}}},
)
async def jobs(
    request: Request,
    who: str = Depends(owner),
    idempotency_key: str | None = Header(default=None),
):
    row = await submit(request, who, idempotency_key)
    key = row["id"]
    return JSONResponse(
        status(row).model_dump(),
        status_code=202,
        headers={"Location": f"/v1/jobs/{key}"},
    )


@app.get("/v1/jobs/{key}", response_model=JobStatus, responses=errors(401, 404))
def job(key: str, request: Request, who: str = Depends(owner)):
    return status(jobrow(request.app.state.store, key, who))


@app.get(
    "/v1/jobs/{key}/result",
    response_class=Response,
    responses={200: BINARY} | errors(401, 404, 409, 422, 500, 503),
)
def job_result(key: str, request: Request, who: str = Depends(owner)):
    store = request.app.state.store
    return result(store, jobrow(store, key, who))


@app.post(
    "/v1/render",
    openapi_extra=BODY,
    response_class=Response,
    responses={200: BINARY} | errors(400, 401, 408, 413, 415, 422, 429, 500, 503),
)
async def sync_render(request: Request, who: str = Depends(owner)):
    return await render_now(request, who)


async def render_now(request, who, task=None):
    store = request.app.state.store
    key = (await submit(request, who, None, task))["id"]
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


def add_image_endpoint(task):
    async def execute(request: Request, who: str = Depends(owner)):
        return await render_now(request, who, task)

    app.add_api_route(
        "/v1/images/" + task.slug,
        execute,
        methods=["POST"],
        name="image_" + task.slug.replace("-", "_"),
        tags=["Image tasks"],
        summary=task.slug.replace("-", " ").capitalize(),
        openapi_extra=task.request_body(),
        response_class=Response,
        responses={200: BINARY} | errors(400, 401, 408, 413, 415, 422, 429, 500, 503),
    )


for image_task in TASKS:
    add_image_endpoint(image_task)
install_contract(app, [task.remote for task in TASKS])

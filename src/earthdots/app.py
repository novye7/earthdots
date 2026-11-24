import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .catalog import ModelCatalog
from .config import (
    DEFAULT_AUTO_RETRIES,
    DEFAULT_TEMPERATURE,
    MAX_AUTO_RETRIES,
    MAX_CONCURRENCY,
    PRESETS,
    PROMPT,
    Settings,
    validate_base_url,
    validate_extra_body,
    validate_key_env,
    validate_model,
    version,
)
from .errors import Problem
from .grid import STEPS, Grid
from .runner import Client, Runner
from .store import Store


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderFields(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    kind: Literal["openai", "systemone"] | None = None
    base_url: str | None = None
    # Omitted keeps the stored key; an empty string clears it.
    api_key: str | None = Field(default=None, max_length=500)
    key_env: str | None = None
    extra_body: dict[str, Any] | None = None

    @field_validator("base_url")
    @classmethod
    def valid_base_url(cls, value):
        return value if value is None else validate_base_url(value)

    @field_validator("key_env")
    @classmethod
    def valid_key_env(cls, value):
        return value if value is None else validate_key_env(value)

    @field_validator("extra_body")
    @classmethod
    def valid_extra_body(cls, value):
        return value if value is None else validate_extra_body(value)


class NewProvider(ProviderFields):
    name: str = Field(min_length=1, max_length=60)
    kind: Literal["openai", "systemone"] = "openai"
    base_url: str


class ModelChoice(Strict):
    provider_id: str | None = None
    model: str | None = None
    temperature: float | None = Field(default=DEFAULT_TEMPERATURE, ge=0, le=2, strict=True)
    # Omitted uses the provider's defaults; an explicit object replaces them for this run.
    extra_body: dict[str, Any] | None = None

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        return value if value is None else validate_model(value)

    @field_validator("extra_body")
    @classmethod
    def valid_extra_body(cls, value):
        return value if value is None else validate_extra_body(value)


class NewRun(ModelChoice):
    mode: Literal["demo", "api"] = "demo"
    step: Literal[1, 2, 5, 10] = 2
    limit: int | None = Field(default=None, ge=1, strict=True)
    concurrency: int = Field(default=1, ge=1, le=MAX_CONCURRENCY, strict=True)
    auto_retries: int = Field(default=DEFAULT_AUTO_RETRIES, ge=0, le=MAX_AUTO_RETRIES, strict=True)


class LocalRequestsMiddleware:
    """Pure ASGI middleware keeps streaming cancellation and disconnect signals intact."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if scope["method"] in ("POST", "PUT", "DELETE", "PATCH"):
            origin = headers.get(b"origin", b"").decode()
            if origin and urlsplit(origin).netloc != headers.get(b"host", b"").decode():
                problem = Problem("cross_site", "Cross-site request rejected", 403)
                return await JSONResponse(problem.payload(), status_code=403)(scope, receive, send)

        async def send_response(message: Message):
            if message["type"] == "http.response.start" and scope["path"].startswith("/api/"):
                message["headers"] = [(key, value) for key, value in message.get("headers", [])
                                      if key.lower() != b"cache-control"] + [(b"cache-control", b"no-store")]
            await send(message)
        await self.app(scope, receive, send_response)


def create_app(settings: Settings | None = None, client: Client | None = None):
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings.database)
        store.recover()
        app.state.store = store
        app.state.grid = Grid(settings.truth_path)
        runner = Runner(store, client or Client(settings))
        app.state.runner = runner
        app.state.catalog = ModelCatalog(runner.client)
        yield
        await runner.close()
        store.close()

    app = FastAPI(title="Earthdots", version=version(), lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    app.add_middleware(LocalRequestsMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=3)

    @app.exception_handler(Problem)
    async def problem(request, error: Problem):
        return JSONResponse(error.payload(), status_code=error.status)

    @app.exception_handler(KeyError)
    async def missing(request, error):
        return JSONResponse(Problem("not_found", "Record not found", 404).payload(), status_code=404)

    @app.exception_handler(ValueError)
    async def rejected(request, error: ValueError):
        return JSONResponse(Problem("invalid_request", str(error), 422).payload(), status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error: RequestValidationError):
        first = error.errors()[0] if error.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", ())[1:])
        message = str(first.get("msg", "Invalid request")).removeprefix("Value error, ")
        return JSONResponse(Problem("invalid_request", f"{field}: {message}" if field else message, 422,
                                    field=field).payload(), status_code=422)

    @app.get("/api/config")
    async def config():
        return {"version": version(), "prompt": PROMPT, "presets": PRESETS, "steps": list(STEPS),
                "defaults": {"temperature": DEFAULT_TEMPERATURE, "auto_retries": DEFAULT_AUTO_RETRIES},
                "max_concurrency": MAX_CONCURRENCY, "max_auto_retries": MAX_AUTO_RETRIES,
                "live_point_limit": settings.live_point_limit,
                "total_live_tokens": app.state.store.total_live_tokens()}

    @app.get("/api/grid/{step}")
    async def grid(step: int):
        if step not in STEPS:
            raise Problem("invalid_step", "Unsupported grid spacing", 400)
        return app.state.grid.get(step)

    @app.get("/api/providers")
    async def providers():
        return app.state.store.providers()

    @app.post("/api/providers", status_code=201)
    async def create_provider(body: NewProvider):
        return app.state.store.save_provider(body.model_dump(exclude_unset=True) | {"kind": body.kind})

    @app.patch("/api/providers/{provider_id}")
    async def update_provider(provider_id: str, body: ProviderFields):
        changes = body.model_dump(exclude_unset=True)
        for field in ("name", "kind", "base_url"):
            if field in changes and changes[field] is None:
                raise ValueError(f"{field} cannot be null")
        return app.state.store.save_provider(changes, provider_id)

    @app.delete("/api/providers/{provider_id}")
    async def delete_provider(provider_id: str):
        app.state.store.delete_provider(provider_id)
        return {"id": provider_id}

    @app.get("/api/providers/{provider_id}/models")
    async def models(provider_id: str, refresh: bool = False):
        store = app.state.store
        row = store.provider_row(provider_id)
        key = store.endpoint({"provider": dict(row)})["key"]
        try:
            return await app.state.catalog.get(dict(row), key, refresh)
        except httpx.HTTPError as error:
            raise Problem("catalog_unreachable", "Could not reach the provider's model list", 502) from error

    @app.get("/api/runs")
    async def runs():
        return app.state.store.list_runs()

    def start_run(body: NewRun, purpose: str = "evaluation"):
        if app.state.runner.busy:
            raise Problem("busy", "Another run is in progress; pause it first")
        total = (180 // body.step) * (360 // body.step)
        if body.limit is not None and body.limit > total:
            raise Problem("limit_exceeds_grid", f"This grid has only {total} points", 400, total=total)
        if body.mode == "api":
            if not body.provider_id:
                raise Problem("provider_required", "Choose a provider first", 400)
            if not body.model:
                raise Problem("model_required", "Enter a model ID first", 400)
            cap = settings.live_point_limit
            if cap is not None and (body.limit or total) > cap:
                raise Problem("live_limit", f"EARTHDOTS_LIVE_POINT_LIMIT allows at most {cap} real requests per run",
                              400, limit=cap)
        run_id = app.state.store.create(
            app.state.grid, body.mode, body.step, body.limit, body.concurrency, model=body.model,
            provider=body.provider_id, purpose=purpose, auto_retries=body.auto_retries,
            temperature=body.temperature, extra_body=body.extra_body)
        try:
            app.state.runner.start(run_id)
        except Problem:
            app.state.store.delete_run(run_id)
            raise
        return app.state.store.summary(run_id)

    @app.post("/api/runs", status_code=201)
    async def create(body: NewRun):
        return start_run(body)

    @app.post("/api/model-tests", status_code=201)
    async def test_model(body: ModelChoice):
        """Send exactly one real request with the run's prompt and parameters."""
        return start_run(NewRun(mode="api", step=2, limit=1, auto_retries=0, **body.model_dump()),
                         purpose="model_test")

    @app.post("/api/runs/{run_id}/retry")
    async def retry(run_id: str):
        if app.state.runner.busy:
            raise Problem("busy", "Another run is in progress; pause it first")
        row = app.state.store.row(run_id)
        if row["mode"] == "api":
            app.state.store.endpoint(json.loads(row["config"]))
        app.state.store.retry_failed(run_id)
        app.state.runner.start(run_id, retry_only=True)
        return app.state.store.summary(run_id)

    @app.get("/api/runs/{run_id}/points/{idx}/attempts")
    async def attempts(run_id: str, idx: int):
        app.state.store.row(run_id)
        return app.state.store.attempts_for_point(run_id, idx)

    @app.get("/api/runs/{run_id}")
    async def run(run_id: str):
        return JSONResponse({"run": app.state.store.summary(run_id), "points": app.state.store.points(run_id)})

    @app.post("/api/runs/{run_id}/pause")
    async def pause(run_id: str):
        app.state.runner.pause(run_id)
        return app.state.store.summary(run_id)

    @app.post("/api/runs/{run_id}/resume")
    async def resume(run_id: str):
        app.state.runner.start(run_id)
        return app.state.store.summary(run_id)

    @app.get("/api/requests/{request_id}")
    async def get_request(request_id: int):
        return app.state.store.request(request_id)

    @app.delete("/api/runs/{run_id}")
    async def delete_run(run_id: str):
        app.state.store.delete_run(run_id)
        return {"id": run_id}

    @app.get("/api/runs/{run_id}/export")
    async def export(run_id: str):
        app.state.store.row(run_id)
        return StreamingResponse(app.state.store.export(run_id), media_type="application/x-ndjson",
                                 headers={"Content-Disposition": f'attachment; filename="earthdots-{run_id}.jsonl"'})

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str, request: Request, since: int = 0):
        app.state.store.row(run_id)
        try:
            cursor = max(0, since, int(request.headers.get("last-event-id", "0")))
        except ValueError:
            raise Problem("invalid_cursor", "Invalid event cursor", 400) from None

        async def stream():
            nonlocal cursor
            ticks = 0
            while True:
                try:
                    row = app.state.store.row(run_id)
                    if row["revision"] > cursor:
                        snapshot = {"run": app.state.store.summary(run_id),
                                    "points": app.state.store.points(run_id, cursor)}
                        cursor = snapshot["run"]["revision"]
                        yield f"id: {cursor}\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
                    elif ticks % 50 == 0:
                        yield ": heartbeat\n\n"
                    if row["state"] in ('completed', 'needs_attention'):
                        return
                except KeyError:
                    return
                ticks += 1
                await asyncio.sleep(0.15)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})

    if (settings.web_dir / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=settings.web_dir / "assets"), name="assets")

        @app.get("/favicon.svg")
        async def favicon():
            return FileResponse(settings.web_dir / "favicon.svg")

        @app.get("/")
        async def index():
            return FileResponse(settings.web_dir / "index.html")
    else:
        @app.get("/")
        async def unbuilt():
            return JSONResponse(Problem(
                "unbuilt", "The web interface has not been built. Run: npm ci && npm run build", 503,
            ).payload(), status_code=503)
    return app

"""Admin API. The stream listener is a different application."""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from sleepscape.runtime import ApiError, Runtime
from sleepscape.safety.guidance import CALIBRATION
from sleepscape.settings import Settings


def create_app(runtime: Runtime | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or (runtime.settings if runtime else Settings())
    runtime = runtime or Runtime(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runtime.startup()
        app.state.runtime = runtime
        yield
        runtime.shutdown()

    app = FastAPI(title="SleepScape", version="0.1.0", lifespan=lifespan)
    app.state.runtime = runtime

    @app.exception_handler(ApiError)
    async def on_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"error": exc.code, "detail": exc.detail, "code": exc.code})

    def guard(request: Request) -> Runtime:
        _authorize(request, runtime.settings)
        return runtime

    @app.get("/api/v1/health")
    def health() -> dict:
        return runtime.health()

    @app.get("/api/v1/ready")
    def ready() -> dict:
        return runtime.ready()

    @app.get("/api/v1/diagnostics")
    def diagnostics(_guard: Runtime = Depends(guard)) -> dict:
        return runtime.diagnostics()

    @app.get("/api/v1/calibration")
    def calibration(lang: str = "es") -> dict:
        return CALIBRATION["en"] if lang.startswith("en") else CALIBRATION["es"]

    @app.get("/api/v1/catalog")
    def catalog(_guard: Runtime = Depends(guard)) -> dict:
        return {"categories": runtime.list_categories(), "sources": runtime.list_sources(), "presets": runtime.list_presets()}

    @app.get("/api/v1/categories")
    def categories(_guard: Runtime = Depends(guard)) -> list:
        return runtime.list_categories()

    @app.post("/api/v1/categories")
    def create_category(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.create_category(payload.get("name", ""), payload.get("name_en", ""), payload.get("icon", "folder"))

    @app.get("/api/v1/sources")
    def sources(_guard: Runtime = Depends(guard)) -> list:
        return runtime.list_sources()

    @app.post("/api/v1/sources")
    def create_source(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.create_source(payload)

    @app.patch("/api/v1/sources/{source_id}")
    def update_source(source_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.update_source(source_id, payload)

    @app.delete("/api/v1/sources/{source_id}")
    def delete_source(source_id: str, _guard: Runtime = Depends(guard)) -> dict:
        runtime.delete_source(source_id)
        return {"deleted": source_id}

    @app.post("/api/v1/sources/{source_id}/duplicate")
    def duplicate_source(source_id: str, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.duplicate_source(source_id)

    @app.post("/api/v1/catalog/restore")
    def restore(_guard: Runtime = Depends(guard)) -> dict:
        return runtime.restore_factory()

    @app.get("/api/v1/assets")
    def assets(_guard: Runtime = Depends(guard)) -> list:
        return runtime.list_assets()

    @app.post("/api/v1/assets/upload")
    async def upload(file: UploadFile = File(...), _guard: Runtime = Depends(guard)) -> dict:
        data = await file.read()
        return runtime.upload_asset(file.filename or "audio.wav", data)

    @app.delete("/api/v1/assets/{asset_id}")
    def delete_asset(asset_id: str, _guard: Runtime = Depends(guard)) -> dict:
        runtime.delete_asset(asset_id)
        return {"deleted": asset_id}

    @app.post("/api/v1/assets/{asset_id}/edit")
    def edit_asset(asset_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.edit_asset(asset_id, payload)

    @app.get("/api/v1/presets")
    def presets(_guard: Runtime = Depends(guard)) -> list:
        return runtime.list_presets()

    @app.post("/api/v1/presets")
    def save_preset(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.save_preset(payload)

    @app.patch("/api/v1/presets/{preset_id}")
    def patch_preset(preset_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        payload["id"] = preset_id
        return runtime.save_preset(payload)

    @app.get("/api/v1/devices")
    def devices(_guard: Runtime = Depends(guard)) -> list:
        return runtime.devices()

    @app.post("/api/v1/devices/{entity_id}/volume")
    def volume(entity_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.set_volume(entity_id, float(payload.get("volume", 0.2)))

    @app.get("/api/v1/sessions")
    def sessions(_guard: Runtime = Depends(guard)) -> list:
        return runtime.list_sessions()

    @app.post("/api/v1/sessions")
    def create_session(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.create_session(payload.get("name", "Habitación"))

    @app.post("/api/v1/sessions/{session_id}/play")
    def play(session_id: str, payload: dict | None = None, _guard: Runtime = Depends(guard)) -> dict:
        payload = payload or {}
        return runtime.play(session_id, payload.get("destinations"), payload.get("preset_id"))

    @app.post("/api/v1/sessions/{session_id}/stop")
    def stop(session_id: str, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.stop(session_id)

    @app.patch("/api/v1/sessions/{session_id}/mix")
    def mix(session_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.set_mix(session_id, payload.get("sources", []), payload.get("master_slider"))

    @app.post("/api/v1/sessions/{session_id}/preset")
    def preset(session_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.apply_preset(session_id, payload["preset_id"], payload.get("transition_seconds"))

    @app.post("/api/v1/sessions/{session_id}/timer")
    def timer(session_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.set_timer(session_id, payload.get("seconds"))

    @app.post("/api/v1/sessions/{session_id}/skip")
    def skip(session_id: str, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.skip_track(session_id)

    @app.post("/api/v1/sessions/{session_id}/timeline")
    def timeline(session_id: str, payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.set_timeline(session_id, payload.get("events", []))

    @app.post("/api/v1/emergency-stop")
    def emergency(_guard: Runtime = Depends(guard)) -> dict:
        return runtime.emergency_stop()

    @app.get("/api/v1/attributions")
    def attributions(_guard: Runtime = Depends(guard)) -> list:
        return runtime.attributions()

    @app.get("/api/v1/settings")
    def read_settings(_guard: Runtime = Depends(guard)) -> dict:
        return runtime.read_settings()

    @app.patch("/api/v1/settings")
    def write_settings(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.update_settings(payload)

    @app.get("/api/v1/export")
    def export(_guard: Runtime = Depends(guard)) -> dict:
        return runtime.export_document()

    @app.post("/api/v1/import")
    def import_document(payload: dict, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.import_document(payload, bool(payload.get("apply", False)))

    @app.post("/api/v1/import/zip")
    async def import_zip(file: UploadFile = File(...), apply: bool = False, _guard: Runtime = Depends(guard)) -> dict:
        return runtime.import_zip(await file.read(), apply)

    @app.get("/api/v1/events")
    async def events(request: Request, _guard: Runtime = Depends(guard)) -> StreamingResponse:
        subscribed = runtime.events.subscribe()

        async def stream():
            try:
                while True:
                    if await request.is_disconnected():
                        break
                    event = await asyncio.to_thread(subscribed.get, True, 15)
                    yield f"data: {json.dumps(event)}\n\n"
            except Exception:
                return
            finally:
                runtime.events.unsubscribe(subscribed)

        return StreamingResponse(stream(), media_type="text/event-stream")

    static_dir = Path(settings.static_dir)
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    return app


def _authorize(request: Request, settings: Settings) -> None:
    if settings.dev_open_auth:
        return
    host = request.client.host if request.client else ""
    if settings.ingress_allow_ip and host == settings.ingress_allow_ip:
        return
    header = request.headers.get("authorization", "")
    if settings.admin_token and header == f"Bearer {settings.admin_token}":
        return
    raise ApiError(401, "unauthorized", "admin credentials are required")

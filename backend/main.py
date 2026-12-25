"""DeskBuddy single-process API entry point."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from auth_routes import router as auth_router
from command_routes import router as command_router
from config import BASE_DIR, service_role, settings
from database import SessionLocal, distributed, engine
from dependencies import get_current_user
from device_credentials import PREFIX, hash_device_token
from device_routes import router as device_router
from logger import event
from migrations import SCHEMA_VERSION, migrate
from models import CommandLog, Device
from notification_store import emit
from protection import RequestProtection, snapshot
from websocket_manager import manager
from workflow_routes import router as history_router
from workflow_store import recover
from assistant_service import router as assistant_router
from assistant_tools import router as tools_router
from assistant_memory import router as memory_router
from assistant_schedule import router as schedule_router, local_clock


def startup():
    if distributed(engine):
        from pg_schema import validate
        from queue_crypto import cipher
        cipher()
        with engine.connect() as connection:
            validate(connection)
        return
    if service_role() != "all":
        raise RuntimeError("SQLite requires the combined service role")
    migrate(engine)
    recover()
    # Preserve credentials enrolled before device tokens were stored as digests.
    with SessionLocal() as db:
        for device in db.query(Device).all():
            if not device.device_token.startswith(PREFIX):
                device.device_token = hash_device_token(device.device_token)
            if device.status == "online":
                emit(db, device.user_id, "device.offline", device.device_id, str(device.last_seen))
            device.status = "offline"
        db.query(CommandLog).filter(CommandLog.status == "pending").update({"status": "unknown"})
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ready = False
    manager.reset_locks()
    try:
        await asyncio.to_thread(startup)
    except Exception:
        event("startup_failed", level=logging.ERROR)
        raise RuntimeError("Database startup failed") from None
    app.state.ready = True
    gateway_task = None
    shared = distributed(engine)
    clock_task = None if shared else asyncio.create_task(local_clock())
    if shared and service_role() in {"all", "gateway"}:
        from pg_gateway import gateway
        gateway_task = asyncio.create_task(gateway.pump())
    event("startup_complete", schema_version=24 if shared else SCHEMA_VERSION, role=service_role())
    try:
        yield
    finally:
        app.state.ready = False
        if clock_task:
            clock_task.cancel()
            await asyncio.gather(clock_task, return_exceptions=True)
        if gateway_task is not None:
            gateway_task.cancel()
            await asyncio.gather(gateway_task, return_exceptions=True)
        await asyncio.to_thread(engine.dispose)
        event("shutdown_complete")


static_dir = BASE_DIR / "static"
local_docs = all((static_dir / name).is_file() for name in ("swagger-ui-bundle.js", "swagger-ui.css"))
app = FastAPI(title="DeskBuddy API", version="3.0.0", lifespan=lifespan, debug=False,
              docs_url=None if local_docs or settings.production else "/docs",
              redoc_url=None if settings.production else "/redoc",
              openapi_url=None if settings.production else "/openapi.json")
if local_docs and not settings.production:
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/docs", include_in_schema=False)
    async def custom_docs():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title=app.title,
                                   swagger_js_url="/static/swagger-ui-bundle.js",
                                   swagger_css_url="/static/swagger-ui.css")


app.include_router(command_router)
if service_role() != "gateway":
    from notifications import router as notification_router
    app.include_router(notification_router)
    app.include_router(auth_router)
    app.include_router(device_router)
    app.include_router(history_router)
    app.include_router(assistant_router)
    app.include_router(tools_router)
    app.include_router(memory_router)
    app.include_router(schedule_router)

if settings.origins:
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins),
                       allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Prefer"],
                       expose_headers=["X-Request-ID", "X-Workflow-ID", "Retry-After",
                                       "Location", "Preference-Applied"])
if settings.hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.hosts), www_redirect=False)
app.add_middleware(RequestProtection)


@app.get("/health")
@app.get("/health/live")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def readiness():
    if getattr(app.state, "ready", False):
        try:
            with engine.connect() as connection:
                version = connection.scalar(text("SELECT MAX(version) FROM deskbuddy_migrations"))
            if distributed(engine):
                from pg_gateway import gateway
                from pg_queue import heartbeat_active
                from pg_schema import VERSION
                if version == VERSION:
                    gateway_ok = service_role() == "api" or gateway.healthy
                    with SessionLocal() as db:
                        if gateway_ok and (service_role() == "gateway" or heartbeat_active(db)):
                            return {"status": "ready"}
            elif version == SCHEMA_VERSION:
                return {"status": "ready"}
        except Exception:
            event("readiness_failed", level=logging.WARNING)
    return JSONResponse({"status": "unavailable"}, status_code=503)


@app.get("/ops/metrics", dependencies=[Depends(get_current_user)])
async def operational_metrics():
    if distributed(engine):
        from pg_queue import metrics
        return {**snapshot(), **await asyncio.to_thread(metrics)}
    return {**snapshot(), "active_device_connections": len(manager.active_connections)}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Input, extra-field names and validation context can contain private values.
    details = [{"type": error["type"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid request payload",
                                                 "details": details})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError):
    event("database_unavailable", level=logging.WARNING)
    return JSONResponse({"detail": "Database unavailable"}, status_code=503, headers={"Retry-After": "1"})


if __name__ == "__main__":
    from serve import main
    main(app)

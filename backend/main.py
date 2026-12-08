"""DeskBuddy single-process API entry point."""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.docs import get_swagger_ui_html
from config import BASE_DIR
import asyncio
from database import engine, SessionLocal
from migrations import migrate
from workflow_store import recover
from workflow_routes import router as history_router
from models import Device, CommandLog
from device_credentials import PREFIX, hash_device_token
from logger import api_logger
from auth_routes import router as auth_router
from device_routes import router as device_router
from command_routes import router as command_router

def startup():
    migrate(engine)
    recover()
    # One-time, backwards-compatible credential migration. Existing agent tokens remain valid.
    with SessionLocal() as db:
        for device in db.query(Device).all():
            if not device.device_token.startswith(PREFIX):
                device.device_token = hash_device_token(device.device_token)
            device.status = "offline"
        db.query(CommandLog).filter(CommandLog.status == "pending").update({"status": "unknown"})
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(startup)
    yield

static_dir = BASE_DIR / "static"
local_docs = all((static_dir / f).is_file() for f in ("swagger-ui-bundle.js", "swagger-ui.css"))
app = FastAPI(title="DeskBuddy API", version="2.2.0", lifespan=lifespan,
              docs_url=None if local_docs else "/docs")
if local_docs:
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    @app.get("/docs", include_in_schema=False)
    async def custom_docs():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title=app.title,
                                   swagger_js_url="/static/swagger-ui-bundle.js", swagger_css_url="/static/swagger-ui.css")

app.include_router(auth_router)
app.include_router(device_router)
app.include_router(command_router)
app.include_router(history_router)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Pydantic errors can contain secret request inputs and non-serializable exceptions.
    details = [{"loc": e.get("loc"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"status": "error", "message": "Invalid request payload", "details": details})

@app.exception_handler(Exception)
async def global_error(request: Request, exc: Exception):
    api_logger.error("Unhandled exception: %s %s (%s)", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=500, content={"status": "error", "message": "Internal server error"})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, ws_max_size=262144, ws_max_queue=16)

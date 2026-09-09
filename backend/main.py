"""
main.py — FastAPI Application Entry Point

Initializes the FastAPI application, connects to the database, 
registers routes, and sets up global exception handlers.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
import traceback

from database import engine, Base
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.docs import get_swagger_ui_html
from logger import api_logger

# Import our new routers
from auth_routes import router as auth_router
from device_routes import router as device_router
from command_routes import router as command_router

# Auto-create the database tables based on our models
Base.metadata.create_all(bind=engine)

# Initialize FastAPI App (disable default docs to serve our own)
app = FastAPI(
    title="DeskBuddy API",
    description="AI-Powered Remote Desktop Assistant Backend",
    version="2.0.0",
    docs_url=None
)

# Mount the static directory
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui_html():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title + " - Swagger UI",
        oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
        swagger_js_url="/static/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger-ui.css",
    )

# Register the routes
app.include_router(auth_router)
app.include_router(device_router)
app.include_router(command_router)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handles Pydantic validation errors nicely."""
    error_msg = f"Validation error for request {request.method} {request.url.path}: {exc.errors()}"
    api_logger.warning(error_msg)
    
    return JSONResponse(
        status_code=422,
        content={
            "status": "error",
            "message": "Invalid request payload",
            "details": exc.errors()
        }
    )

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catches unhandled exceptions."""
    error_msg = f"Unhandled exception on {request.method} {request.url.path}: {str(exc)}"
    api_logger.error(error_msg)
    api_logger.error(traceback.format_exc())
    
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": "Internal server error occurred."
        }
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

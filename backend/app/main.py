"""FastAPI application entrypoint for PhishGuard."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.v1.routes import router as v1_router
from .config import ROOT_DIR, settings
from .deps import build_container
from .schemas.contracts import ErrorDetail, ErrorResponse
from .services.analysis_service import new_request_id

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.container = build_container()
    yield


app = FastAPI(
    title="PhishGuard API",
    version="1.0.0",
    description="Explainable phishing URL, message, and screenshot analysis API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-Device-Key"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    container = getattr(request.app.state, "container", None)
    if container and request.url.path.startswith(settings.api_prefix):
        forwarded = request.headers.get("x-forwarded-for", "") if settings.trust_proxy else ""
        client_ip = (
            forwarded.split(",")[0].strip()
            if forwarded
            else (request.client.host if request.client else "local")
        )
        if not container.rate_limiter.allow(client_ip):
            err = ErrorResponse(
                request_id=new_request_id(),
                error=ErrorDetail(
                    code="RATE_LIMITED",
                    message="Too many requests in a short window. Please wait a moment and retry.",
                    retryable=True,
                ),
            )
            return JSONResponse(status_code=429, content=err.model_dump())

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    loc = first.get("loc", [])
    field = str(loc[-1]) if loc else None
    msg = str(first.get("msg", "Invalid request payload."))
    err = ErrorResponse(
        request_id=new_request_id(),
        error=ErrorDetail(code="VALIDATION_ERROR", message=msg, field=field, retryable=False),
    )
    return JSONResponse(status_code=422, content=err.model_dump())


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Never leak stack traces, model paths, or raw user inputs to clients.
    err = ErrorResponse(
        request_id=new_request_id(),
        error=ErrorDetail(
            code="INTERNAL_ERROR",
            message="An unexpected processing error occurred. Please retry.",
            retryable=True,
        ),
    )
    return JSONResponse(status_code=500, content=err.model_dump())


app.include_router(v1_router, prefix=settings.api_prefix)

# Serve built React frontend from the same origin when frontend/dist exists
# (used by Docker / single-service deployments; ignored during Vite dev server).
if (FRONTEND_DIST / "index.html").is_file():
    _assets_dir = FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
else:
    @app.get("/")
    def root():
        return {"service": "PhishGuard API", "docs": "/docs", "health": f"{settings.api_prefix}/health"}

import utils.cuda_libpath  # noqa: F401  Linux production: fix the torch CUDA library path
import os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.staticfiles import StaticFiles

import config
from tasks.celery_app import celery_app  # noqa: F401  register the default Celery app (Redis broker)
import tasks.ai_tasks  # noqa: F401
import tasks.ingest_tasks  # noqa: F401
import tasks.stats_tasks  # noqa: F401
from routers import (
    analysis as analysis_router,
    annotation as annotation_router,
    auth as auth_router,
    compare as compare_router,
    download as download_router,
    sbfsem as sbfsem_router,
    image as image_router,
    ingest as ingest_router,
    statistics as statistics_router,
    system as system_router,
)
from utils.database.minio_db import ensure_buckets
from utils.database.mysql_db import ensure_database_exists, init_tables
from utils.database.redis_db import get_redis
from utils.demo_readonly import (
    demo_readonly_reject_body,
    should_block_demo_write,
)
from utils.errors import BizError
from utils.json_util import json_safe_validation_errors, validation_errors_for_log
from utils.log_util import get_logger, setup_logger
from utils.restricted_static import RestrictedStaticFiles


setup_logger()
logger = get_logger("app")


app = FastAPI(
    title="iView API",
    version="0.1.0",
    docs_url="/docs" if getattr(config, "OPENAPI_ENABLED", False) else None,
    redoc_url="/redoc" if getattr(config, "OPENAPI_ENABLED", False) else None,
    openapi_url="/openapi.json" if getattr(config, "OPENAPI_ENABLED", False) else None,
)


# ============ CORS ============
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============ Security response headers ============
# Only fill in defaults; do not override headers the endpoint sets itself (e.g. the strict CSP of the sandbox SVG).
# The full CSP is enforced (no unsafe-eval).
_SECURITY_HEADERS = {
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    # frame-src allows blob: (EDS PDF iframe preview)
    # connect-src includes data: blob: (3D meshes/textures are read through fetch from data/blob URLs)
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self' data: blob:; "
        "font-src 'self' data:; media-src 'self' blob:; frame-src 'self' blob:; "
        "frame-ancestors 'self'; object-src 'none'; base-uri 'self'"
    ),
}


@app.middleware("http")
async def _security_headers(request, call_next):
    """Add security headers to all responses"""
    response = await call_next(request)
    for k, v in _SECURITY_HEADERS.items():
        if k not in response.headers:
            response.headers[k] = v
    return response


# ============ Read-only demo account write interception ============
# Returns HTTP 200 + business code (some gateways replace 403 with a 404 page, so the front end cannot get the JSON)
# Decided by the role/username in the database, so stale JWT roles do not matter
@app.middleware("http")
async def _demo_readonly_guard(request: Request, call_next):
    """reviewer / demo usernames: reject save, modify and delete; allow pure-computation POST and all GET"""
    api_prefix = (config.API_PREFIX or "/emview/api").rstrip("/")
    path = request.url.path or ""
    if not path.startswith(api_prefix):
        return await call_next(request)
    from utils.demo_readonly import resolve_demo_identity

    identity = resolve_demo_identity(
        authorization=request.headers.get("authorization") or "",
        access_token=request.query_params.get("access_token") or "",
    )
    if not should_block_demo_write(request.method, path, identity):
        return await call_next(request)
    logger.info("Demo read-only block %s %s", request.method, path)
    # Must use 200: once a gateway swallows a 403 the front end only sees a fake 404 and the message text is lost
    return JSONResponse(status_code=200, content=demo_readonly_reject_body())


# ============ Route registration (unified /emview/api prefix) ============
app.include_router(auth_router.router, prefix=config.API_PREFIX)
app.include_router(system_router.router, prefix=config.API_PREFIX)
app.include_router(image_router.router, prefix=config.API_PREFIX)
app.include_router(ingest_router.router, prefix=config.API_PREFIX)
app.include_router(analysis_router.router, prefix=config.API_PREFIX)
app.include_router(annotation_router.router, prefix=config.API_PREFIX)
app.include_router(statistics_router.router, prefix=config.API_PREFIX)
app.include_router(compare_router.router, prefix=config.API_PREFIX)
app.include_router(download_router.router, prefix=config.API_PREFIX)
app.include_router(sbfsem_router.router, prefix=config.API_PREFIX)


# ============ Static media serving ============
data_dir_abs = os.path.abspath(config.DATA_DIR)
os.makedirs(data_dir_abs, exist_ok=True)
app.mount(config.MEDIA_PREFIX, RestrictedStaticFiles(directory=data_dir_abs), name="media")


# ============ Global exceptions ============
@app.exception_handler(BizError)
async def biz_exception_handler(_: Request, exc: BizError):
    logger.warning("Business exception code=%s msg=%s", exc.code, exc.message)
    return JSONResponse(
        status_code=exc.http_status,
        content={
            "code": exc.code,
            "message": exc.message,
            **({"detail": exc.detail} if getattr(exc, "detail", None) is not None else {}),
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    logger.warning("Request parameter validation failed: %s", validation_errors_for_log(exc.errors()))
    return JSONResponse(
        status_code=422,
        content={
            "code": 10001,
            "message": "Invalid parameters",
            "detail": json_safe_validation_errors(exc.errors()),
        },
    )


@app.exception_handler(Exception)
async def fallback_handler(_: Request, exc: Exception):
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"code": 10500, "message": "Internal server error"},
    )


# ============ Startup and shutdown events ============
@app.on_event("startup")
def on_startup() -> None:
    """Startup: auto-create the database / sync the schema / create the bucket / test Redis"""
    logger.info("iView starting...")
    try:
        ensure_database_exists()
        init_tables()
    except Exception as exc:
        logger.error("MySQL initialization failed: %s", exc, exc_info=True)
    try:
        get_redis()
    except Exception as exc:
        logger.warning("Redis unavailable, skipping: %s", exc)
    try:
        ensure_buckets()
    except Exception as exc:
        logger.warning("MinIO unavailable, skipping: %s", exc)
    try:
        from utils.database.mysql_db import SessionLocal
        from services import permission_service, research_group_service

        db = SessionLocal()
        try:
            permission_service.ensure_reviewer_role(db)
            result = research_group_service.purge_expired_archives(db)
            if result.get("purged_count"):
                logger.info("Automatically cleaned up %d expired archives", result["purged_count"])
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Archive auto-cleanup failed, skipping: %s", exc)
    logger.info("iView startup complete")


@app.on_event("shutdown")
def on_shutdown() -> None:
    logger.info("iView shutting down")


# ============ Middleware: access logging ============
@app.middleware("http")
async def access_log(request: Request, call_next):
    response = await call_next(request)
    logger.info("%s %s -> %s", request.method, request.url.path, response.status_code)
    return response


# ============ Production front end (build output backend/static/dist) ============
_BACK_ROOT = os.path.dirname(os.path.abspath(__file__))
_FRONT_DIST = os.path.join(_BACK_ROOT, "static", "dist")
_FRONT_INDEX = os.path.join(_FRONT_DIST, "index.html")
_SERVE_FRONTEND = os.path.isfile(_FRONT_INDEX)

if _SERVE_FRONTEND:
    _assets_dir = os.path.join(_FRONT_DIST, "assets")
    if os.path.isdir(_assets_dir):
        app.mount(
            f"/{config.PROJECT_NAME}/assets",
            StaticFiles(directory=_assets_dir),
            name="frontend_assets",
        )

    @app.get(f"/{config.PROJECT_NAME}/")
    @app.get(f"/{config.PROJECT_NAME}")
    async def serve_frontend_root():
        """Production home page (Vue history mode)"""
        return FileResponse(_FRONT_INDEX)

    @app.get(f"/{config.PROJECT_NAME}/{{path:path}}")
    async def serve_frontend_routes(path: str):
        """Production front-end routes; API and media paths are not intercepted"""
        if path.startswith("api/") or path.startswith("media/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Not Found")
        static_path = os.path.join(_FRONT_DIST, path)
        if os.path.isfile(static_path):
            return FileResponse(static_path)
        return FileResponse(_FRONT_INDEX)

    logger.info("Production front end mounted static/dist -> /%s/", config.PROJECT_NAME)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=config.PORT, reload=False)

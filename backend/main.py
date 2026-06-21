import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from backend.config import settings
from backend.core.middleware import RequestIDMiddleware, TimingMiddleware
from backend.core.prompt_library.loader import PackRegistry

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.DEBUG if settings.is_development else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────────────────────
    logger.info("OmniGuard starting up (env=%s)", settings.APP_ENV)

    # Verify DB connection
    from backend.db.session import engine
    try:
        with engine.connect() as conn:
            from sqlalchemy import text
            conn.execute(text("SELECT 1"))
        logger.info("Database connection verified")
    except Exception as exc:
        logger.error("Database connection failed: %s", exc)

    # Load prompt packs
    registry = PackRegistry()
    registry.load_all(settings.PROMPT_PACKS_DIR)
    app.state.pack_registry = registry

    # Connect Redis (non-fatal if unavailable)
    try:
        import redis as redis_lib
        pool = redis_lib.from_url(settings.REDIS_URL, decode_responses=True)
        pool.ping()
        app.state.redis = pool
        logger.info("Redis connection established")
    except Exception as exc:
        logger.warning("Redis unavailable (rate limiting disabled): %s", exc)
        app.state.redis = None

    yield

    # ── Shutdown ─────────────────────────────────────────────
    logger.info("OmniGuard shutting down")
    if getattr(app.state, "redis", None):
        app.state.redis.close()


app = FastAPI(
    title="OmniGuard",
    description="LLM Red Teaming & Safety Evaluation Framework — Phase 1",
    version="0.1.0",
    lifespan=lifespan,
)

# ── Middleware (order matters: outermost added last) ──────────────────────────
app.add_middleware(TimingMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global error handlers ─────────────────────────────────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "details": exc.errors(),
                "request_id": request_id,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    errors = []
    for err in exc.errors():
        clean_err = {
            "type": err.get("type"),
            "loc": err.get("loc"),
            "msg": err.get("msg"),
            "input": str(err.get("input")) if err.get("input") is not None else None,
        }
        errors.append(clean_err)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "details": errors,
                "request_id": request_id,
            }
        },
    ) 

# ── Health ────────────────────────────────────────────────────────────────────
@app.get("/health", tags=["system"], summary="Liveness check")
def health():
    return {"status": "ok", "env": settings.APP_ENV, "version": "0.1.0"}


# ── Routers ───────────────────────────────────────────────────────────────────
from backend.api.auth import router as auth_router
from backend.api.targets import router as targets_router
from backend.api.campaigns import router as campaigns_router
from backend.api.packs import router as packs_router

app.include_router(auth_router, prefix="/auth")
app.include_router(targets_router, prefix="/targets")
app.include_router(campaigns_router, prefix="/campaigns")
app.include_router(packs_router, prefix="/packs")

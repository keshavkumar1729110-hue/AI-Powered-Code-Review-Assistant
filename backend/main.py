"""Sentinel AI FastAPI application entrypoint."""

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from backend.analytics.router import router as analytics_router
from backend.api.health import router as health_router
from backend.api.organizations import router as organizations_router
from backend.api.webhooks import router as webhooks_router
from backend.assistant.router import router as assistant_router
from backend.authentication.router import router as auth_router
from backend.core.config import get_settings
from backend.core.errors import register_exception_handlers
from backend.core.logging import configure_logging, get_logger, request_id_ctx
from backend.core.rate_limit import RateLimiter
from backend.findings.router import router as findings_router
from backend.fixes.router import router as fixes_router
from backend.repositories.router import router as repositories_router
from backend.reviews.router import router as reviews_router
from backend.rules.router import router as rules_router
from backend.visualizer.router import router as visualizer_router

logger = get_logger(__name__)

_DOCS_CSP_EXCLUDED_PATHS: frozenset[str] = frozenset(
    {
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/openapi.json",
    }
)
_HSTS_ENVIRONMENTS: frozenset[str] = frozenset({"staging", "production"})


def _apply_security_headers(
    request: Request,
    response: Response,
    *,
    environment: str,
) -> None:
    """Apply baseline HTTP security headers without clobbering route-specific headers."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path not in _DOCS_CSP_EXCLUDED_PATHS:
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'",
        )
    if environment in _HSTS_ENVIRONMENTS:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    logger.info(
        "Sentinel AI API starting",
        extra={"extra_data": {"environment": settings.environment, "api_prefix": settings.api_v1_prefix}},
    )
    yield
    logger.info("Sentinel AI API shutting down")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Evidence-based AI code review and software intelligence platform.",
        lifespan=lifespan,
    )
    app.state.rate_limiter = RateLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "HTTP request handled",
                extra={
                    "extra_data": {
                        "method": request.method,
                        "path": request.url.path,
                        "duration_ms": duration_ms,
                    }
                },
            )
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = req_id
        _apply_security_headers(request, response, environment=get_settings().environment)
        return response

    register_exception_handlers(app)

    api_v1 = APIRouter(prefix=settings.api_v1_prefix)
    api_v1.include_router(health_router)
    api_v1.include_router(auth_router)
    api_v1.include_router(organizations_router)
    api_v1.include_router(repositories_router)
    api_v1.include_router(reviews_router)
    api_v1.include_router(visualizer_router)
    api_v1.include_router(findings_router)
    api_v1.include_router(fixes_router)
    api_v1.include_router(assistant_router)
    api_v1.include_router(rules_router)
    api_v1.include_router(webhooks_router)
    api_v1.include_router(analytics_router)

    app.include_router(health_router)
    app.include_router(api_v1)
    return app


app = create_app()

"""FastAPI application factory with CORS, security headers, rate limiting, and structured request logs."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import STATIC_DIR, router
from app.cloud_manager import CloudResourceManager
from app.config import Settings, get_settings
from app.finops_engine import FinOpsWasteClassifier
from app.logger import get_logger
from app.security import SlidingWindowRateLimiter
from app.storage import FinOpsStorage


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    settings = custom_settings or get_settings()
    logger = get_logger("finops.api", settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Autonomous Cloud FinOps telemetry classifier, KMeans waste optimizer, and remediation gateway.",
    )
    application.state.settings = settings
    application.state.storage = FinOpsStorage(settings.sqlite_path, resource_group=settings.azure_resource_group)
    application.state.classifier = FinOpsWasteClassifier(n_clusters=3)
    application.state.cloud_manager = CloudResourceManager(settings, application.state.storage)
    application.state.rate_limiter = SlidingWindowRateLimiter(settings.rate_limit_per_min)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.middleware("http")
    async def security_and_telemetry_middleware(request: Request, call_next):
        client_host = request.client.host if request.client else "unknown"
        if not application.state.rate_limiter.check(client_host):
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Retry shortly."})

        req_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)

        response.headers["X-Request-Id"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://code.jquery.com; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'"
        )
        logger.info(
            "http_request",
            extra={
                "extra": {
                    "req_id": req_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latency_ms": duration_ms,
                }
            },
        )
        return response

    if Path(STATIC_DIR).exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    application.include_router(router)
    return application


app = create_app()

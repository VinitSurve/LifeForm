"""LIFEFORM FastAPI application entrypoint."""

from contextlib import asynccontextmanager
import hashlib
import json
import logging
import time
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import close_all_pools
from app.core.errors import (
    LifeFormError,
    generic_http_error_handler,
    lifeform_error_handler,
    validation_error_handler,
)
from app.core.rate_limit import rate_limiter

request_logger = logging.getLogger("lifeform.http")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        yield
    finally:
        close_all_pools()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        lifespan=_lifespan,
    )

    def _apply_security_headers(response, path: str, request_id: str) -> None:
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if "/account/" in path or "/cloud/backup/" in path or "/cloud/backups" in path or "/records/" in path:
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"

    @app.middleware("http")
    async def attach_security_and_request_headers(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or str(uuid4())
        request.state.request_id = request_id
        path = request.url.path
        t0 = time.monotonic()

        if settings.rate_limit_enabled and request.method != "OPTIONS" and not path.endswith("/health"):
            # Derive caller identity from authoritative AWS Lambda Function URL sourceIp or socket peer,
            # never trusting spoofable X-Forwarded-For leftmost hops or unverified Authorization headers.
            aws_event = request.scope.get("aws.event")
            source_ip = ""
            if isinstance(aws_event, dict):
                source_ip = (
                    aws_event.get("requestContext", {}).get("http", {}).get("sourceIp") or ""
                ).strip()
            if not source_ip:
                source_ip = request.client.host if request.client else "unknown"
            caller_key = hashlib.sha256(source_ip.encode("utf-8")).hexdigest()[:16]
            is_sensitive = any(
                seg in path for seg in ("/extract-ocr", "/cloud/backup", "/ai/explain", "/simulator/", "/account/")
            )
            limit = settings.rate_limit_sensitive_rpm if is_sensitive else settings.rate_limit_default_rpm
            bucket_scope = "sensitive" if is_sensitive else "default"
            allowed, retry_after = rate_limiter.check_and_record(f"{bucket_scope}:{caller_key}", limit)
            if not allowed:
                rate_resp = JSONResponse(
                    status_code=429,
                    content={
                        "error_code": "RATE_LIMITED",
                        "message": "Too many requests; please retry shortly.",
                        "details": None,
                        "request_id": request_id,
                    },
                    headers={"Retry-After": str(retry_after)},
                )
                _apply_security_headers(rate_resp, path, request_id)
                return rate_resp

        response = await call_next(request)
        _apply_security_headers(response, path, request_id)
        duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
        route_obj = request.scope.get("route")
        route_template = getattr(route_obj, "path", None) or path
        request_logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "method": request.method,
                    "route": route_template,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "request_id": request_id,
                }
            )
        )
        return response

    # Register CORS AFTER custom HTTP middleware so CORS headers wrap 429 & error responses too.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_exception_handler(LifeFormError, lifeform_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(HTTPException, generic_http_error_handler)

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()

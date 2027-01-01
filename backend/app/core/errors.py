"""Standardized LIFEFORM API error models and exception handlers."""

from uuid import uuid4
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: dict | list | None = None
    request_id: str


class LifeFormError(HTTPException):
    def __init__(self, status_code: int, error_code: str, message: str, details=None):
        super().__init__(status_code=status_code, detail=message)
        self.error_code = error_code
        self.message = message
        self.details = details


def _req_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid4())


async def lifeform_error_handler(request: Request, exc: LifeFormError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
            request_id=_req_id(request),
        ).model_dump(),
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=ErrorResponse(
            error_code="UNPROCESSABLE_ENTITY",
            message="Request payload failed validation.",
            details=exc.errors(),
            request_id=_req_id(request),
        ).model_dump(),
    )


async def generic_http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code_map = {
        400: "VALIDATION_ERROR",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        422: "UNPROCESSABLE_ENTITY",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error_code=code_map.get(exc.status_code, "INTERNAL_ERROR"),
            message=str(exc.detail),
            details=None,
            request_id=_req_id(request),
        ).model_dump(),
    )

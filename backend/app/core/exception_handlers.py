from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.core.logging import logger


def _apply_cors_headers(request: Request, response: JSONResponse) -> JSONResponse:
    """
    Ensures CORS headers are attached to error responses, even when exceptions
    are caught outside normal ASGI middleware flows (e.g. ServerErrorMiddleware).
    """
    origin = request.headers.get("origin")
    if origin and (origin in settings.CORS_ORIGINS or "*" in settings.CORS_ORIGINS):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "*"
        response.headers["Vary"] = "Origin"
    return response


async def recoverysim_exception_handler(
    request: Request, exc: RecoverySimException
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.warning(
        f"Handled application exception: {exc.code} - {exc.message}",
        extra={"request_id": request_id, "details": exc.details},
    )
    response = JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "request_id": request_id,
            }
        },
    )
    retry_after = exc.details.get("retry_after_seconds") if isinstance(exc.details, dict) else None
    if retry_after is not None:
        response.headers["Retry-After"] = str(retry_after)
    return _apply_cors_headers(request, response)


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    errors = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err.get("loc", []))
        errors.append(
            {
                "field": loc,
                "message": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
        )

    logger.info(
        f"Request validation failure on {request.url.path}",
        extra={"request_id": request_id, "errors": errors},
    )

    response = JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Input validation failed for request parameters.",
                "details": {"validation_errors": errors},
                "request_id": request_id,
            }
        },
    )
    return _apply_cors_headers(request, response)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.error(
        f"Unhandled server error on {request.method} {request.url.path}: {str(exc)}",
        exc_info=True,
        extra={"request_id": request_id},
    )
    # Mask internal stack traces in response to prevent information leakage
    response = JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred while processing the request.",
                "details": {},
                "request_id": request_id,
            }
        },
    )
    return _apply_cors_headers(request, response)

from typing import Any


class RecoverySimException(Exception):
    """Base exception class for RecoverySim AI application errors."""

    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class ResourceNotFoundError(RecoverySimException):
    """Raised when an entity is not found within the queried workspace."""

    def __init__(self, resource_type: str, resource_id: str):
        super().__init__(
            message=f"{resource_type} with ID '{resource_id}' was not found.",
            code="RESOURCE_NOT_FOUND",
            status_code=404,
            details={"resource_type": resource_type, "resource_id": resource_id},
        )


class WorkspaceAccessDeniedError(RecoverySimException):
    """Raised when a user attempts to access a resource belonging to another workspace."""

    def __init__(self, workspace_id: str):
        super().__init__(
            message=f"Access denied to workspace '{workspace_id}'.",
            code="WORKSPACE_ACCESS_DENIED",
            status_code=403,
            details={"workspace_id": workspace_id},
        )


class AuthenticationError(RecoverySimException):
    """Raised when authentication credentials are invalid or expired."""

    def __init__(self, message: str = "Invalid or expired authentication credentials."):
        super().__init__(
            message=message,
            code="AUTHENTICATION_FAILED",
            status_code=401,
        )


class AuthorizationError(RecoverySimException):
    """Raised when an authenticated user lacks sufficient role permissions."""

    def __init__(self, message: str = "Insufficient permissions to perform this operation."):
        super().__init__(
            message=message,
            code="FORBIDDEN",
            status_code=403,
        )


class SimulationSafetyViolationError(RecoverySimException):
    """Raised when a simulation scenario violates configured safety constraints."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(
            message=message,
            code="SIMULATION_SAFETY_VIOLATION",
            status_code=400,
            details=details,
        )


class SimulationExecutionError(RecoverySimException):
    """Raised when a simulation encounters an unrecoverable runtime failure."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(
            message=message,
            code="SIMULATION_EXECUTION_ERROR",
            status_code=500,
            details=details,
        )


class RecoveryActionDeniedError(RecoverySimException):
    """Raised when a recovery action is executed without required human approval."""

    def __init__(
        self, message: str = "Recovery action denied: explicit human authorization required."
    ):
        super().__init__(
            message=message,
            code="RECOVERY_ACTION_DENIED",
            status_code=403,
        )


class ValidationFailedError(RecoverySimException):
    """Raised when domain-level validation fails."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(
            message=message,
            code="VALIDATION_FAILED",
            status_code=422,
            details=details,
        )


class DocumentProcessingError(RecoverySimException):
    """Raised when document extraction, parsing, or chunking fails."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(
            message=message,
            code="DOCUMENT_PROCESSING_FAILED",
            status_code=422,
            details=details,
        )


class EmbeddingDimensionMismatchError(RecoverySimException):
    """Raised when an embedding provider produces vectors not matching the database vector schema."""

    def __init__(self, actual_dim: int, expected_dim: int):
        super().__init__(
            message=(
                f"Embedding provider returned vectors with {actual_dim} dimensions, "
                f"which does not match the configured schema dimension of {expected_dim}."
            ),
            code="LLM_EMBEDDING_DIMENSION_MISMATCH",
            status_code=502,
            details={"actual_dimensions": actual_dim, "expected_dimensions": expected_dim},
        )


class PayloadTooLargeError(RecoverySimException):
    """Raised when an uploaded file or payload exceeds the maximum allowed size limit."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(
            message=message,
            code="PAYLOAD_TOO_LARGE",
            status_code=413,
            details=details,
        )


FileTooLargeError = PayloadTooLargeError


class RateLimitExceededError(RecoverySimException):
    """Raised when an operation exceeds configured rate limit thresholds."""

    def __init__(
        self,
        message: str = "Rate limit exceeded. Please retry after the cooldown period.",
        retry_after_seconds: int = 60,
        details: dict[str, Any] | None = None,
    ):
        combined_details = {"retry_after_seconds": retry_after_seconds}
        if details:
            combined_details.update(details)
        super().__init__(
            message=message,
            code="RATE_LIMIT_EXCEEDED",
            status_code=429,
            details=combined_details,
        )
        self.retry_after_seconds = retry_after_seconds

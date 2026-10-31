from typing import Any, Dict, Optional


class AppException(Exception):
    """Base application exception for standardized HTTP error formatting."""
    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class UnauthorizedError(AppException):
    def __init__(self, message: str = "You are not signed in or your session has expired.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, code="UNAUTHORIZED", status_code=401, details=details)


class ForbiddenError(AppException):
    def __init__(self, message: str = "You do not have permission to perform this action.", code: str = "FORBIDDEN", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, code=code, status_code=403, details=details)


class SeparationOfDutiesViolation(ForbiddenError):
    def __init__(self, author_id: str, analysis_id: str):
        super().__init__(
            message=f"Separation of duties violation: Author '{author_id}' cannot review or approve own analysis '{analysis_id}'.",
            code="SEPARATION_OF_DUTIES_VIOLATION",
            details={"authorId": author_id, "analysisId": analysis_id}
        )


class CsrfViolationError(ForbiddenError):
    def __init__(self, origin: str):
        super().__init__(
            message=f"CSRF protection violation: Untrusted Origin '{origin}' rejected for state-changing request.",
            code="CSRF_VIOLATION",
            details={"origin": origin}
        )


class NotFoundError(AppException):
    def __init__(self, resource: str, identifier: str):
        super().__init__(
            message=f"{resource} '{identifier}' was not found.",
            code="NOT_FOUND",
            status_code=404,
            details={"resource": resource, "identifier": identifier}
        )


class ConflictError(AppException):
    def __init__(self, message: str, code: str = "CONFLICT", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, code=code, status_code=409, details=details)


class ReviewConflictError(ConflictError):
    def __init__(self, analysis_id: str, current_status: str):
        super().__init__(
            message=f"Conflict: Analysis '{analysis_id}' is already finalized or in status '{current_status}'.",
            code="REVIEW_CONFLICT",
            details={"analysisId": analysis_id, "currentStatus": current_status}
        )


class ValidationError(AppException):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, code="VALIDATION_ERROR", status_code=422, details=details)


class IdempotencyPayloadMismatchError(ValidationError):
    def __init__(self, key: str):
        super().__init__(
            message=f"Idempotency key '{key}' was previously executed with a different request payload.",
            details={"idempotencyKey": key}
        )
        self.code = "IDEMPOTENCY_PAYLOAD_MISMATCH"

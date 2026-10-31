from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str = Field(..., description="Machine-readable error code")
    message: str = Field(..., description="Human-readable error description")
    details: Optional[Dict[str, Any]] = Field(default=None, description="Optional diagnostic attributes")


class ErrorEnvelope(BaseModel):
    """
    Unified API Error Envelope matching the approved specification:
    {
      "error": {
        "code": "VALIDATION_ERROR",
        "message": "...",
        "details": { ... }
      }
    }
    """
    error: ErrorDetail

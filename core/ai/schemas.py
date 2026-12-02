"""Pydantic schemas, LLM transport dataclasses, and domain exceptions for AI suggestions."""
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

ALLOWED_CATEGORIES = Literal[
    'documentation',
    'marketing',
    'product',
    'engineering',
    'media',
    'commerce',
    'other',
]


class AISuggestOutput(BaseModel):
    """Structured output contract returned by LLM providers and deterministic fallback."""

    suggestions: list[str] = Field(min_length=3, max_length=5)
    suggested_title: str = Field(min_length=1, max_length=255)
    category: ALLOWED_CATEGORIES


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Normalized prompt envelope passed to an LLMClient implementation."""

    prompt_input: str
    system_instruction: str


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Provider-agnostic completion payload and non-PII token telemetry."""

    raw_text: str
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0


class AIServiceError(Exception):
    """Base domain error for AI link metadata suggestion."""

    status_code = 400
    error_code = 'validation_error'

    def __init__(self, message, details=None):
        self.details = details if isinstance(details, dict) else {}
        super().__init__(message)


class AIValidationError(AIServiceError):
    status_code = 400
    error_code = 'validation_error'


class AIQuotaExceededError(AIServiceError):
    status_code = 429
    error_code = 'ai_quota_exceeded'

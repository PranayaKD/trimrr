"""Unified JSON error envelope handler and domain API exception primitives."""
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    MethodNotAllowed,
    NotAcceptable,
    NotAuthenticated,
    NotFound,
    ParseError,
    PermissionDenied,
    Throttled,
    UnsupportedMediaType,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

_EXCEPTION_CODE_MAP = (
    (ValidationError, 'validation_error'),
    (ParseError, 'validation_error'),
    (AuthenticationFailed, 'authentication_failed'),
    (NotAuthenticated, 'not_authenticated'),
    (PermissionDenied, 'permission_denied'),
    (DjangoPermissionDenied, 'permission_denied'),
    (NotFound, 'not_found'),
    (Http404, 'not_found'),
    (Throttled, 'rate_limited'),
    (MethodNotAllowed, 'method_not_allowed'),
    (NotAcceptable, 'not_acceptable'),
    (UnsupportedMediaType, 'unsupported_media_type'),
)

_STATUS_CODE_MAP = {
    status.HTTP_400_BAD_REQUEST: 'validation_error',
    status.HTTP_401_UNAUTHORIZED: 'not_authenticated',
    status.HTTP_403_FORBIDDEN: 'permission_denied',
    status.HTTP_404_NOT_FOUND: 'not_found',
    status.HTTP_405_METHOD_NOT_ALLOWED: 'method_not_allowed',
    status.HTTP_409_CONFLICT: 'conflict',
    status.HTTP_429_TOO_MANY_REQUESTS: 'rate_limited',
    status.HTTP_503_SERVICE_UNAVAILABLE: 'service_unavailable',
}

_DOMAIN_EXCEPTION_MAP = {
    'LinkValidationError': (status.HTTP_400_BAD_REQUEST, 'validation_error'),
    'AIValidationError': (status.HTTP_400_BAD_REQUEST, 'validation_error'),
    'LinkConflictError': (status.HTTP_409_CONFLICT, 'conflict'),
    'QuotaExceededError': (status.HTTP_403_FORBIDDEN, 'quota_exceeded'),
    'GuestLimitError': (status.HTTP_403_FORBIDDEN, 'quota_exceeded'),
    'AIQuotaExceededError': (status.HTTP_429_TOO_MANY_REQUESTS, 'ai_quota_exceeded'),
    'PaymentOwnershipError': (status.HTTP_403_FORBIDDEN, 'permission_denied'),
    'PaymentConfigError': (status.HTTP_503_SERVICE_UNAVAILABLE, 'service_unavailable'),
    'WebhookConfigError': (status.HTTP_503_SERVICE_UNAVAILABLE, 'service_unavailable'),
}


class DomainAPIException(APIException):
    """DRF-compatible domain error carrying an explicit API contract error code."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = 'Request could not be completed.'
    default_code = 'validation_error'
    error_code = 'validation_error'

    def __init__(self, detail=None, code=None, status_code=None, details=None):
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.error_code = code
        self.extra_details = details if isinstance(details, dict) else {}
        super().__init__(detail=detail or self.default_detail, code=self.error_code)


def _get_request_id(context):
    request = context.get('request') if context else None
    if request is None:
        return None
    request_id = getattr(request, 'request_id', None)
    if request_id:
        return request_id
    django_request = getattr(request, '_request', None)
    return getattr(django_request, 'request_id', None)


def _normalize_value(value):
    if isinstance(value, dict):
        return {str(k): _normalize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_value(item) for item in value]
    return str(value)


def _first_error_text(value):
    if isinstance(value, dict):
        if 'non_field_errors' in value:
            text = _first_error_text(value['non_field_errors'])
            if text:
                return text
        for item in value.values():
            text = _first_error_text(item)
            if text:
                return text
        return ''
    if isinstance(value, (list, tuple)):
        for item in value:
            text = _first_error_text(item)
            if text:
                return text
        return ''
    return str(value) if value is not None else ''


def _resolve_error_code(exc, status_code):
    explicit_code = getattr(exc, 'error_code', None)
    if explicit_code:
        return explicit_code
    for exc_cls, mapped_code in _EXCEPTION_CODE_MAP:
        if isinstance(exc, exc_cls):
            return mapped_code
    if status_code in _STATUS_CODE_MAP:
        return _STATUS_CODE_MAP[status_code]
    if status_code >= 500:
        return 'internal_error'
    return 'validation_error'


def _build_details_and_message(exc, data):
    extra = getattr(exc, 'extra_details', None) or getattr(exc, 'details', None)
    normalized_extra = _normalize_value(extra) if isinstance(extra, dict) else {}
    if isinstance(data, dict):
        if set(data.keys()) == {'detail'}:
            return str(data['detail']), normalized_extra
        if 'detail' in data:
            details = {
                str(k): _normalize_value(v)
                for k, v in data.items()
                if k != 'detail'
            }
            details.update(normalized_extra)
            return str(data['detail']), details
        details = _normalize_value(data)
        message = _first_error_text(data) or 'Validation failed.'
        return message, details

    if isinstance(data, list):
        normalized = _normalize_value(data)
        message = str(normalized[0]) if normalized else 'Validation failed.'
        return message, {'non_field_errors': normalized}

    message = str(data) if data else 'Request failed.'
    return message, normalized_extra


def api_exception_handler(exc, context):
    """Format DRF and domain exceptions into the standard error envelope."""
    response = drf_exception_handler(exc, context)
    request_id = _get_request_id(context)

    if response is None:
        mapped = _DOMAIN_EXCEPTION_MAP.get(type(exc).__name__)
        explicit_status = getattr(exc, 'status_code', None)
        explicit_code = getattr(exc, 'error_code', None)
        if mapped or (explicit_status and explicit_code):
            status_code = explicit_status or mapped[0]
            code = explicit_code or mapped[1]
            extra = getattr(exc, 'details', None)
            details = _normalize_value(extra) if isinstance(extra, dict) else {}
            message = str(exc) or 'Request failed.'
            return Response(
                {
                    'error': {
                        'code': code,
                        'message': message,
                        'details': details,
                        'request_id': request_id,
                    }
                },
                status=status_code,
            )
        return None

    code = _resolve_error_code(exc, response.status_code)
    message, details = _build_details_and_message(exc, response.data)
    response.data = {
        'error': {
            'code': code,
            'message': message,
            'details': details,
            'request_id': request_id,
        }
    }
    return response

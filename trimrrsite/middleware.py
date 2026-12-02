"""Middleware assigning a sanitized correlation ID to every request and response."""
import re
import uuid

_REQUEST_ID_RE = re.compile(r'[A-Za-z0-9_-]{1,64}')


class RequestIDMiddleware:
    """Propagates a valid incoming X-Request-ID or generates a bounded req_ ID."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw_id = request.META.get('HTTP_X_REQUEST_ID', '').strip()
        if _REQUEST_ID_RE.fullmatch(raw_id):
            request_id = raw_id
        else:
            request_id = f'req_{uuid.uuid4().hex[:16]}'

        request.request_id = request_id
        response = self.get_response(request)
        response['X-Request-ID'] = request_id
        return response

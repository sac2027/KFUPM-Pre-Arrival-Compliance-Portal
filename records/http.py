"""JSON responses with the same hardening headers the pages get, and one error shape: {code, message}."""
import functools
import json
import logging

from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt

log = logging.getLogger('records')

SECURITY_HEADERS = {
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
}


def json_response(status: int, body, extra: dict[str, str] | None = None) -> HttpResponse:
    response = HttpResponse(json.dumps(body, ensure_ascii=False, separators=(',', ':')), status=status, content_type='application/json; charset=utf-8')
    for name, value in {**SECURITY_HEADERS, **(extra or {})}.items():
        response[name] = value
    return response


def error(status: int, code: str, message: str, extra: dict[str, str] | None = None) -> HttpResponse:
    return json_response(status, {'code': code, 'message': message}, extra)


class HttpError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}


def api(*methods: str):
    """
    Marks a view as a JSON API endpoint: Bearer-token auth (so no CSRF cookie), only the listed methods, raised
    HttpErrors become responses, and anything else is a 500 without details (logged by message, never a body).
    """

    def wrap(view):
        @csrf_exempt
        @functools.wraps(view)
        def handler(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            if request.method not in methods:
                return error(405, 'method_not_allowed', 'Method not allowed.', {'Allow': ', '.join(methods)})
            try:
                return view(request, *args, **kwargs)
            except HttpError as e:
                return error(e.status, e.code, e.message, e.extra)
            except Exception as e:  # noqa: BLE001 - the last line of defence
                log.error('unhandled %s: %s', type(e).__name__, e)
                return error(500, 'internal', 'Something went wrong on our side. Please try again.')

        return handler

    return wrap


def content_length(request: HttpRequest) -> int:
    try:
        return int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        return 0


def read_body(request: HttpRequest, max_bytes: int, too_large: HttpError) -> bytes:
    if content_length(request) > max_bytes:
        raise too_large
    body = request.body
    if len(body) > max_bytes:
        raise too_large
    return body


def read_json(request: HttpRequest, max_bytes: int = 64 * 1024):
    body = read_body(request, max_bytes, HttpError(413, 'too_large', 'Request too large.'))
    try:
        return json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise HttpError(400, 'bad_json', 'Request body must be JSON.') from None


def bearer_token(request: HttpRequest) -> str:
    auth = request.META.get('HTTP_AUTHORIZATION', '')
    return auth[7:] if auth.startswith('Bearer ') else ''

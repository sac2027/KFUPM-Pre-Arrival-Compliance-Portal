"""The single-page app's HTML. Every non-API page path answers with dist/index.html; the app reads the #step itself."""
from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.views.decorators.http import require_safe

from .headers import headers_for, site_rules

_cache: dict[str, tuple[float, bytes]] = {}


def _index_html() -> bytes | None:
    path = Path(settings.FRONTEND_DIST) / 'index.html'
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return None
    cached = _cache.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    body = path.read_bytes()
    _cache[str(path)] = (mtime, body)
    return body


@require_safe
def spa(request: HttpRequest, path: str = '') -> HttpResponse:
    # A missing file (anything with an extension, e.g. /assets/old-hash.js) is a 404, not the app.
    if '.' in path.rsplit('/', 1)[-1]:
        return HttpResponse('Not found', status=404, content_type='text/plain; charset=utf-8')
    body = _index_html()
    if body is None:
        return HttpResponse('The front end has not been built yet: run `npm run build`.', status=503, content_type='text/plain; charset=utf-8')
    response = HttpResponse(body, content_type='text/html; charset=utf-8')
    for name, value in headers_for(request.path, site_rules()).items():
        response[name] = value
    response.setdefault('Cache-Control', 'public, max-age=0, must-revalidate')
    return response

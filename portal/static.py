"""Serves the Vite build (dist/) the way Cloudflare Pages did: files at their own paths, headers from public/_headers."""
from django.conf import settings as django_settings
from whitenoise.middleware import WhiteNoiseMiddleware

from .headers import headers_for, site_rules

#: Build-tool files that are configuration, not part of the site.
_HIDDEN = {'/_headers', '/_redirects', '/_routes.json'}


def add_site_headers(headers, path, url):
    """WhiteNoise hook: apply the matching `_headers` rules (they replace WhiteNoise's own Cache-Control)."""
    for name, value in headers_for(url, site_rules()).items():
        headers[name] = value


class _WithHeadersHook:
    """Django settings, plus the headers hook (WhiteNoise wants a callable there, which a settings module cannot hold)."""

    def __init__(self, base):
        self._base = base

    def __getattr__(self, name):
        return add_site_headers if name == 'WHITENOISE_ADD_HEADERS_FUNCTION' else getattr(self._base, name)


class SiteFilesMiddleware(WhiteNoiseMiddleware):
    def __init__(self, get_response=None, settings=django_settings):
        super().__init__(get_response, _WithHeadersHook(settings))
        for url in _HIDDEN:
            self.files.pop(url, None)

    def find_file(self, url):  # used instead of self.files when autorefresh is on (DEBUG)
        return None if url in _HIDDEN else super().find_file(url)

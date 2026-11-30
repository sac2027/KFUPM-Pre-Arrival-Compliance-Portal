"""
Reads `public/_headers` (the format Cloudflare and Netlify use) so the security headers and cache rules for the app
keep one source of truth: the same file the unit test in tests/unit/headers.test.ts checks.

    /path/*            a rule: a path pattern, `*` matches anything
      Header: value    an indented header line belonging to the rule above

Every rule whose pattern matches applies; a header set by two rules is joined with ", " (as Cloudflare does).
"""
import re
from functools import lru_cache
from pathlib import Path


def parse_headers_file(text: str) -> list[tuple[re.Pattern[str], dict[str, str]]]:
    rules: list[tuple[re.Pattern[str], dict[str, str]]] = []
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith('#'):
            continue
        if not raw[0].isspace():
            pattern = '^' + '.*'.join(re.escape(part) for part in raw.strip().split('*')) + '$'
            current = {}
            rules.append((re.compile(pattern), current))
        elif current is not None and ':' in raw:
            name, value = raw.split(':', 1)
            current[name.strip()] = value.strip()
    return rules


def headers_for(path: str, rules: list[tuple[re.Pattern[str], dict[str, str]]]) -> dict[str, str]:
    out: dict[str, str] = {}
    lower: dict[str, str] = {}  # header names are case-insensitive
    for pattern, headers in rules:
        if not pattern.match(path):
            continue
        for name, value in headers.items():
            key = lower.setdefault(name.lower(), name)
            out[key] = f'{out[key]}, {value}' if key in out else value
    return out


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> list[tuple[re.Pattern[str], dict[str, str]]]:
    return parse_headers_file(Path(path).read_text(encoding='utf-8'))


def site_rules() -> list[tuple[re.Pattern[str], dict[str, str]]]:
    from django.conf import settings

    path = Path(settings.SITE_HEADERS_FILE)
    if not path.is_file():
        return []
    return _load(str(path), path.stat().st_mtime)

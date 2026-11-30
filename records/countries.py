"""
The nationality list, read from src/data/countries.ts so the browser's dropdown and the API share one list.
That file is plain data: one `['XX', "Name"],` entry per line.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

_ENTRY = re.compile(r"""\[\s*'([A-Z]{2})'\s*,\s*("(?:[^"\\]|\\.)*")\s*\]""")


def parse_countries(text: str) -> dict[str, str]:
    return {code: json.loads(name) for code, name in _ENTRY.findall(text)}


@lru_cache(maxsize=1)
def countries() -> dict[str, str]:
    from django.conf import settings

    return parse_countries(Path(settings.COUNTRIES_FILE).read_text(encoding='utf-8'))


def country_name(code: str) -> str | None:
    """English name for a code, or None when the code is not in the list."""
    return countries().get(code)

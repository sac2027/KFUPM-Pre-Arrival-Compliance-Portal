"""
How typed sign-in details are compared with the roster. Pure functions, shared by the API (records/) and the roster
importer, so both sides normalise identically.
"""
import re
import unicodedata

_ARABIC_DIGITS = re.compile('[٠-٩۰-۹]')
_NOT_PASSPORT = re.compile('[^A-Z0-9]')
_NAME_SPLIT = re.compile(r'[\s\-·・]+')


def _ascii_digits(s: str) -> str:
    return _ARABIC_DIGITS.sub(lambda m: str(ord(m.group(0)) & 0xF), s)


def normalise_passport(s: str) -> str:
    """Upper-case letters and digits only (the roster key)."""
    return _NOT_PASSPORT.sub('', _ascii_digits(unicodedata.normalize('NFKC', s)).upper())


def normalise_email(s: str) -> str:
    return unicodedata.normalize('NFKC', s).strip().lower()


def name_key(s: str) -> list[str]:
    """Lower-case tokens without diacritics: "Mai Nguyễn" → ["mai", "nguyen"]. Hyphens split, apostrophes stay."""
    stripped = ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.category(c).startswith('M'))
    lowered = stripped.lower().replace('’', "'").replace('ʼ', "'")
    return [t for t in _NAME_SPLIT.split(lowered) if t]


def names_match(typed: str, roster: str) -> bool:
    """
    Order-free containment: every token of the shorter name appears in the longer one. One token is enough only when
    the roster name itself has one; otherwise at least two must match, so "Sara" cannot claim "Sara Ahmed Alqahtani".
    """
    a, b = name_key(typed), name_key(roster)
    if not a or not b:
        return False
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < min(2, len(long)):
        return False
    pool = set(long)
    return all(t in pool for t in short)

"""Sign-in input: normalising what the student typed and comparing it with a roster row."""
import re
import unicodedata
from dataclasses import dataclass

from roster.matching import names_match, normalise_email, normalise_passport

_EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
_PASSPORT = re.compile(r'[A-Z0-9]{5,20}')


@dataclass(frozen=True)
class VerifyInput:
    passport: str
    name: str
    email: str


def parse_verify_body(body) -> VerifyInput | None:
    """Normalises the request; None when anything is missing or malformed (the caller answers 400)."""
    if not isinstance(body, dict):
        return None
    passport_raw, name_raw, email_raw = body.get('passportNumber'), body.get('fullName'), body.get('email')
    if not all(isinstance(v, str) for v in (passport_raw, name_raw, email_raw)):
        return None
    passport = normalise_passport(passport_raw)
    name = ' '.join(unicodedata.normalize('NFKC', name_raw).split()).lower()
    email = normalise_email(email_raw)
    if not _PASSPORT.fullmatch(passport) or not 2 <= len(name) <= 200 or not _EMAIL.fullmatch(email) or len(email) > 254:
        return None
    return VerifyInput(passport, name, email)


def match_student(typed: VerifyInput, roster) -> bool:
    """Passport, email and name must all agree with an active roster row. Name is compared loosely."""
    if roster is None or roster.status != 'active':
        return False
    return (
        normalise_passport(roster.passport_number) == typed.passport
        and normalise_email(roster.email) == typed.email
        and names_match(typed.name, roster.full_name)
    )


def mask_email(email: str) -> str:
    at = email.find('@')
    return '•••' if at <= 0 else f'{email[0]}•••{email[at:]}'

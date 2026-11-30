"""CSV → validated, normalised roster rows → upserts. Used by `manage.py import_roster` and its tests."""
import csv
import io
import re
from dataclasses import dataclass

from .matching import normalise_email, normalise_passport

HEADER = ['passport_number', 'full_name', 'email', 'nationality', 'program', 'intake_term', 'status']
_EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
_PASSPORT = re.compile(r'[A-Z0-9]{5,20}')


@dataclass(frozen=True)
class RosterRow:
    passport_number: str
    full_name: str
    email: str
    nationality: str | None
    program: str | None
    intake_term: str | None
    status: str


def parse_roster_csv(text: str) -> tuple[list[RosterRow], list[str]]:
    """Good rows and one message per bad row (with its line number). A wrong header rejects the whole file."""
    table = [r for r in csv.reader(io.StringIO(text.lstrip('﻿'))) if any(f.strip() for f in r)]
    header = [h.strip().lower() for h in (table[0] if table else [])]
    if header != HEADER:
        return [], [f'header must be exactly: {",".join(HEADER)}']
    rows: list[RosterRow] = []
    errors: list[str] = []
    seen: set[str] = set()
    for i, cells in enumerate(table[1:]):
        line = i + 2

        def get(k: str) -> str:
            idx = HEADER.index(k)
            return cells[idx].strip() if idx < len(cells) else ''

        passport = normalise_passport(get('passport_number'))
        email = normalise_email(get('email'))
        name = ' '.join(get('full_name').split())
        status = (get('status') or 'active').lower()
        if not _PASSPORT.fullmatch(passport):
            errors.append(f'line {line}: passport_number must be 5-20 letters and digits')
        elif not _EMAIL.fullmatch(email):
            errors.append(f'line {line}: email is not valid')
        elif not 2 <= len(name) <= 200:
            errors.append(f'line {line}: full_name is missing or too long')
        elif passport in seen:
            errors.append(f'line {line}: duplicate passport_number {passport}')
        elif status not in ('active', 'withdrawn'):
            errors.append(f'line {line}: status must be active or withdrawn')
        else:
            seen.add(passport)
            rows.append(RosterRow(passport, name, email, get('nationality') or None, get('program') or None, get('intake_term') or None, status))
    return rows, errors


def upsert(rows: list[RosterRow]) -> int:
    """Inserts new students and updates existing ones by passport number, in one transaction."""
    from django.db import transaction

    from .models import Student

    with transaction.atomic(using='roster'):
        for r in rows:
            Student.objects.update_or_create(
                passport_number=r.passport_number,
                defaults={'full_name': r.full_name, 'email': r.email, 'nationality': r.nationality, 'program': r.program, 'intake_term': r.intake_term, 'status': r.status},
            )
    return len(rows)

"""Reference numbers, sessions, timestamps and the documents store shared by the API views."""
import hashlib
import secrets
from datetime import datetime, timezone

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.utils import timezone as djtz

from .http import HttpError, bearer_token
from .models import SignInSession, Submission
from .tokens import verify_session

#: Unambiguous upper-case alphabet (no 0/O, 1/I) for reference numbers a student may read out over the phone.
ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def generate_reference(now: datetime | None = None) -> str:
    now = now or djtz.now()
    code = ''.join(ALPHABET[b % len(ALPHABET)] for b in secrets.token_bytes(6))
    return f'PACF-{now.astimezone(timezone.utc).year}-{code}'


def now_ms() -> datetime:
    """The current UTC time to the millisecond (what JavaScript's Date can represent)."""
    now = djtz.now()
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def iso(dt: datetime) -> str:
    """2026-11-02T08:15:00.000Z, the format JavaScript's Date.toISOString() produces."""
    dt = dt.astimezone(timezone.utc)
    return dt.strftime('%Y-%m-%dT%H:%M:%S.') + f'{dt.microsecond // 1000:03d}Z'


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def session_expired() -> HttpError:
    return HttpError(401, 'session_expired', 'Your session has expired. Please sign in again.')


def require_session(request) -> SignInSession:
    """Bearer token → live session row, or 401 session_expired (one code for missing, invalid, unknown and expired)."""
    token = bearer_token(request)
    sid = verify_session(token, settings.SESSION_SECRET) if token else None
    if not sid:
        raise session_expired()
    row = SignInSession.objects.filter(sid=sid).first()
    if row is None or row.expires_at < djtz.now():
        raise session_expired()
    return row


def own_submission(session: SignInSession, submission_id: str) -> Submission | None:
    """The record, but only for the session that created it."""
    if session.submission_id != submission_id:
        return None
    return Submission.objects.filter(id=submission_id).first()


def documents():
    return storages['documents']


def put_document(key: str, data: bytes) -> None:
    store = documents()
    if store.exists(key):
        store.delete(key)
    saved = store.save(key, ContentFile(data))
    if saved != key:  # a storage that renamed the file would orphan the record
        raise RuntimeError(f'document stored under an unexpected name: {saved}')


def get_document(key: str) -> bytes | None:
    store = documents()
    if not store.exists(key):
        return None
    with store.open(key, 'rb') as f:
        return f.read()

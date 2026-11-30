"""Everything the browser may send for a submission, re-checked here because the browser is not trusted."""
import base64
import binascii
import re
from dataclasses import dataclass

from .countries import country_name
from .terms import TERM_IDS

MAX_SIGNATURE_BYTES = 2 * 1024 * 1024
_DATA_URL = re.compile(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/]+=*)')


@dataclass(frozen=True)
class Signature:
    method: str  # draw | upload
    data: bytes
    content_type: str  # image/png | image/jpeg


@dataclass(frozen=True)
class SubmissionInput:
    nationality: str  # English country name, from the ISO code the form sends
    accepted_term_ids: tuple[str, ...]
    signature: Signature


class Invalid(Exception):
    pass


def _decode_data_url(data_url) -> tuple[bytes, str] | None:
    if not isinstance(data_url, str):
        return None
    m = _DATA_URL.fullmatch(data_url)
    if not m:
        return None
    b64 = m.group(2).rstrip('=')
    if len(b64) % 4 == 1:
        return None
    try:
        data = base64.b64decode(b64 + '=' * (-len(b64) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None
    return data, 'image/png' if m.group(1) == 'png' else 'image/jpeg'


def sniff_image(data: bytes) -> str | None:
    """Trusts the bytes, not the label."""
    if len(data) >= 8 and data[:4] == b'\x89PNG':
        return 'image/png'
    if len(data) >= 3 and data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    return None


def is_pdf(data: bytes) -> bool:
    return len(data) > 4 and data[:4] == b'%PDF'


def parse_submission_body(body) -> SubmissionInput:
    """The validated submission, or raises Invalid with a message for the student."""
    if not isinstance(body, dict):
        raise Invalid('Request body must be an object.')
    code = body.get('nationality')
    nationality = country_name(code) if isinstance(code, str) else None
    if not nationality:
        raise Invalid('nationality must be one of the listed countries.')
    ids = body.get('acceptedTermIds')
    if not isinstance(ids, list) or tuple(ids) != TERM_IDS:
        raise Invalid('All five terms must be accepted, in order.')
    sig = body.get('signature')
    if not isinstance(sig, dict) or sig.get('method') not in ('draw', 'upload'):
        raise Invalid('signature.method must be draw or upload.')
    decoded = _decode_data_url(sig.get('dataUrl'))
    if not decoded:
        raise Invalid('signature.dataUrl must be a PNG or JPEG data URL.')
    data, labelled = decoded
    if not data:
        raise Invalid('The signature image is empty.')
    if len(data) > MAX_SIGNATURE_BYTES:
        raise Invalid('The signature image is larger than 2 MB.')
    sniffed = sniff_image(data)
    if not sniffed or sniffed != labelled:
        raise Invalid('The signature image is not a valid PNG or JPEG.')
    return SubmissionInput(nationality, TERM_IDS, Signature(sig['method'], data, sniffed))

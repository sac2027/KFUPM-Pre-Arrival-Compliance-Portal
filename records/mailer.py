"""
The student's copy of the signed declaration. Three drivers, chosen by EMAIL_MODE:
  log     writes the message to the outbox table (development and tests)
  resend  Resend's HTTP API (RESEND_API_KEY)
  smtp    Django's own mail settings (EMAIL_HOST, EMAIL_PORT, ...): the natural choice for a KFUPM mail relay
Sending never raises: the result says what happened and the API records it.
"""
import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from django.conf import settings

from .services import sha256_hex

RIYADH = timezone(timedelta(hours=3), 'GMT+3')  # Saudi Arabia keeps UTC+3 all year
RESEND_URL = 'https://api.resend.com/emails'


@dataclass(frozen=True)
class DeclarationEmail:
    to: str
    full_name: str
    reference_number: str
    submitted_at: datetime
    pdf: bytes
    submission_id: str


@dataclass(frozen=True)
class SendResult:
    status: str  # sent | logged | failed
    message_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class Message:
    from_address: str
    to: list[str]
    subject: str
    text: str
    attachment_name: str
    reply_to: str | None = None
    bcc: list[str] = field(default_factory=list)


def attachment_name(reference: str) -> str:
    return f'KFUPM-PACF-{reference}.pdf'


def when(dt: datetime) -> str:
    """2 November 2026 at 11:15 GMT+3 (Riyadh time, zone shown)."""
    local = dt.astimezone(RIYADH)
    return f'{local.day} {MONTHS[local.month - 1]} {local.year} at {local:%H:%M} GMT+3'


MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December')


def body(name: str, ref: str, received: str) -> str:
    return '\n'.join(
        [
            f'Dear {name},',
            '',
            'Thank you. KFUPM has received your signed Pre-Arrival Compliance Form for International Students.',
            f'Your reference number is {ref}. It was received on {received}.',
            '',
            'A copy of the signed declaration is attached as a PDF. Please keep it for your records and bring it with you when you arrive.',
            '',
            'If you did not submit this form, reply to this email.',
            '',
            'Deanship of Student Affairs',
            'King Fahd University of Petroleum & Minerals',
        ]
    )


def build_message(m: DeclarationEmail, cfg=settings) -> Message:
    """What gets sent, independent of the driver."""
    return Message(
        from_address=cfg.EMAIL_FROM,
        to=[m.to],
        reply_to=cfg.EMAIL_REPLY_TO or None,
        bcc=[cfg.EMAIL_BCC] if cfg.EMAIL_BCC else [],
        subject=f'Your signed Pre-Arrival Compliance Form ({m.reference_number})',
        text=body(m.full_name, m.reference_number, when(m.submitted_at)),
        attachment_name=attachment_name(m.reference_number),
    )


def _log(m: DeclarationEmail, msg: Message) -> SendResult:
    from .models import OutboxEmail

    OutboxEmail.objects.create(
        submission_id=m.submission_id,
        to_address=m.to,
        from_address=msg.from_address,
        reply_to=msg.reply_to,
        bcc=msg.bcc[0] if msg.bcc else None,
        subject=msg.subject,
        text_body=msg.text,
        attachment_name=msg.attachment_name,
        attachment_sha256=sha256_hex(m.pdf),
        attachment_bytes=len(m.pdf),
    )
    return SendResult('logged')


def _resend(m: DeclarationEmail, msg: Message, api_key: str, opener=urllib.request.urlopen) -> SendResult:
    if not api_key:
        return SendResult('failed', error='RESEND_API_KEY is not set')
    payload = {
        'from': msg.from_address,
        'to': msg.to,
        'subject': msg.subject,
        'text': msg.text,
        'attachments': [{'filename': msg.attachment_name, 'content': base64.b64encode(m.pdf).decode('ascii')}],
    }
    if msg.reply_to:
        payload['reply_to'] = msg.reply_to
    if msg.bcc:
        payload['bcc'] = msg.bcc
    request = urllib.request.Request(
        RESEND_URL,
        data=json.dumps(payload).encode(),
        method='POST',
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json', 'User-Agent': 'pacf-portal'},
    )
    try:
        with opener(request, timeout=20) as res:
            data = json.loads(res.read() or b'{}')
        return SendResult('sent', message_id=str(data.get('id', '')))
    except urllib.error.HTTPError as e:
        text = e.read().decode('utf-8', 'replace')[:300]
        return SendResult('failed', error=f'resend {e.code}: {text}')
    except Exception as e:  # noqa: BLE001 - network errors of every kind become "failed"
        return SendResult('failed', error=str(getattr(e, 'reason', e)) or 'network error')


def _smtp(m: DeclarationEmail, msg: Message) -> SendResult:
    from django.core.mail import EmailMessage
    from django.core.mail.message import make_msgid

    message_id = make_msgid(domain=msg.from_address.rsplit('@', 1)[-1].strip('> ') or None)
    email = EmailMessage(
        subject=msg.subject,
        body=msg.text,
        from_email=msg.from_address,
        to=msg.to,
        bcc=msg.bcc,
        reply_to=[msg.reply_to] if msg.reply_to else None,
        headers={'Message-ID': message_id},
    )
    email.attach(msg.attachment_name, m.pdf, 'application/pdf')
    try:
        email.send(fail_silently=False)
    except Exception as e:  # noqa: BLE001
        return SendResult('failed', error=f'smtp: {e}'[:300])
    return SendResult('sent', message_id=message_id)


def send_declaration_email(m: DeclarationEmail, cfg=settings, opener=urllib.request.urlopen) -> SendResult:
    msg = build_message(m, cfg)
    mode = cfg.EMAIL_MODE
    if mode == 'resend':
        return _resend(m, msg, cfg.RESEND_API_KEY, opener)
    if mode == 'smtp':
        return _smtp(m, msg)
    return _log(m, msg)

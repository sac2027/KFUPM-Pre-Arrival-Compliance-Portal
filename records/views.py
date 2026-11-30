"""
The API the browser talks to (src/services/authService.ts and dbService.ts). Same paths, status codes and bodies as
the Cloudflare Pages Functions it replaces:

  GET  /api/health                              every database and the documents store answer
  POST /api/verify                              sign in against the roster → {session, token}
  POST /api/submissions                         record the declaration (Bearer) → 201 {id, referenceNumber, submittedAt}
  PUT  /api/submissions/<id>/document           store the browser-rendered PDF and email it → {emailStatus, emailTo}
  POST /api/submissions/<id>/resend-email       try the email again from the stored PDF
  GET  /api/submissions/<id>/document.pdf       the student's own stored PDF
"""
import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connections, transaction
from django.http import HttpRequest, HttpResponse

from roster.models import Student

from . import throttle
from .http import HttpError, api, content_length, error, json_response, read_body, read_json
from .mailer import DeclarationEmail, attachment_name, send_declaration_email
from .models import EmailStatus, SignInSession, Submission
from .services import documents, generate_reference, get_document, iso, now_ms, own_submission, put_document, require_session, session_expired, sha256_hex
from .tokens import sign_session
from .validate import Invalid, is_pdf, parse_submission_body
from .verify import mask_email, match_student, parse_verify_body

SESSION_TTL_SECONDS = 30 * 60
WINDOW_SECONDS = 15 * 60
PASSPORT_LIMIT = 5
IP_LIMIT = 100  # failures per IP per window; successes never count (shared campus and household IPs)
NO_MATCH = {'code': 'no_match', 'message': 'These details do not match our records. Check each one, typing your name exactly as it appears in your passport.'}
MAX_SUBMISSION_BYTES = 3 * 1024 * 1024
MAX_PDF_BYTES = 8 * 1024 * 1024
DONE = (EmailStatus.SENT, EmailStatus.LOGGED)


def _db_ok(alias: str) -> bool:
    try:
        with connections[alias].cursor() as c:
            c.execute('SELECT 1')
            return c.fetchone() == (1,)
    except Exception:  # noqa: BLE001
        return False


def _documents_ok() -> bool:
    try:
        documents().listdir('')
        return True
    except Exception:  # noqa: BLE001
        return False


@api('GET', 'HEAD')
def health(request: HttpRequest) -> HttpResponse:
    """Confirms every backing store answers. No data is returned."""
    roster, records, docs = _db_ok('roster'), _db_ok('default'), _documents_ok()
    ok = roster and records and docs
    return json_response(200 if ok else 503, {'ok': ok, 'roster': roster, 'records': records, 'documents': docs})


def client_ip(request: HttpRequest) -> str:
    header = settings.CLIENT_IP_HEADER
    if header and request.META.get(header):
        return request.META[header].split(',')[-1].strip()  # the entry the trusted proxy added
    return request.META.get('REMOTE_ADDR') or '0.0.0.0'


@api('POST')
def verify(request: HttpRequest) -> HttpResponse:
    """
    {fullName, email, passportNumber} (the nationality the student picks is recorded later, never checked).
    One generic failure for every kind of mismatch, so the response never reveals which field was wrong or whether
    the passport exists. Failed attempts are throttled per passport and per (hashed) IP; successes are not counted.
    """
    typed = parse_verify_body(read_json(request))
    if typed is None:
        return error(400, 'bad_request', 'Full name, email and passport number are required.')

    ip_key = f'ip:{throttle.hash_ip(client_ip(request), settings.SESSION_SECRET)}'
    passport_key = f'p:{typed.passport}'
    ip_ok, ip_wait = throttle.peek(ip_key, IP_LIMIT, WINDOW_SECONDS)
    passport_ok, passport_wait = throttle.peek(passport_key, PASSPORT_LIMIT, WINDOW_SECONDS)
    if not ip_ok or not passport_ok:
        wait = max(ip_wait or 0, passport_wait or 0)
        return error(429, 'too_many_attempts', 'Too many attempts. Please wait before trying again.', {'Retry-After': str(wait)})

    student = Student.objects.filter(passport_number=typed.passport).first()
    if not match_student(typed, student):
        throttle.bump(ip_key, IP_LIMIT, WINDOW_SECONDS)
        throttle.bump(passport_key, PASSPORT_LIMIT, WINDOW_SECONDS)
        return json_response(401, NO_MATCH)

    sid = str(uuid.uuid4())
    issued_at = now_ms()
    expires_at = issued_at + timedelta(seconds=SESSION_TTL_SECONDS)
    SignInSession.objects.create(sid=sid, passport_number=student.passport_number, issued_at=issued_at, expires_at=expires_at)
    throttle.clear(passport_key)
    token = sign_session(sid, settings.SESSION_SECRET, SESSION_TTL_SECONDS)
    return json_response(
        200,
        {
            'session': {
                'sessionId': sid,
                'student': {'fullName': student.full_name, 'email': mask_email(student.email), 'passportLast4': student.passport_number[-4:]},
                'issuedAt': iso(issued_at),
                'expiresAt': iso(expires_at),
            },
            'token': token,
        },
    )


@api('POST')
def submissions(request: HttpRequest) -> HttpResponse:
    """
    (Bearer) {nationality, acceptedTermIds, signature: {method, dataUrl}}
    Records the declaration for the verified student. Who they are comes from the roster via the session, never from
    the body. One submission per session.
    """
    session = require_session(request)
    if session.used_at:
        return error(409, 'already_submitted', 'This sign-in has already been used to submit a declaration.')
    try:
        parsed = parse_submission_body(read_json(request, MAX_SUBMISSION_BYTES))
    except Invalid as e:
        return error(400, 'invalid_submission', str(e))

    student = Student.objects.filter(passport_number=session.passport_number).first()
    if student is None:
        raise session_expired()

    sub_id = str(uuid.uuid4())
    submitted_at = now_ms()
    signature = parsed.signature
    signature_key = f'submissions/{sub_id}/signature.{"png" if signature.content_type == "image/png" else "jpg"}'
    put_document(signature_key, signature.data)

    # Reference numbers are random; on the rare collision, draw again.
    for attempt in range(5):
        reference = generate_reference(submitted_at)
        try:
            with transaction.atomic():
                claimed = SignInSession.objects.filter(sid=session.sid, used_at__isnull=True).update(used_at=submitted_at, submission_id=sub_id)
                if not claimed:  # a second request with the same sign-in got there first
                    raise HttpError(409, 'already_submitted', 'This sign-in has already been used to submit a declaration.')
                Submission.objects.create(
                    id=sub_id,
                    reference_number=reference,
                    full_name=student.full_name,
                    passport_last4=student.passport_number[-4:],
                    email=student.email,
                    nationality=parsed.nationality,
                    locale='en',
                    accepted_term_ids=json.dumps(list(parsed.accepted_term_ids), separators=(',', ':')),
                    signature_method=signature.method,
                    signature_key=signature_key,
                    submitted_at=submitted_at,
                    user_agent=request.META.get('HTTP_USER_AGENT', '')[:300],
                )
            break
        except IntegrityError:  # the only unique column besides the fresh UUID is the reference number
            if attempt == 4:
                raise
    return json_response(201, {'id': sub_id, 'referenceNumber': reference, 'submittedAt': iso(submitted_at)})


def _email(row: Submission, pdf: bytes) -> None:
    result = send_declaration_email(
        DeclarationEmail(to=row.email, full_name=row.full_name, reference_number=row.reference_number, submitted_at=row.submitted_at, pdf=pdf, submission_id=row.id)
    )
    row.email_status = result.status
    row.email_message_id = result.message_id if result.status == EmailStatus.SENT else None
    row.email_error = result.error if result.status == EmailStatus.FAILED else None
    row.email_sent_at = None if result.status == EmailStatus.FAILED else now_ms()
    row.save(update_fields=['email_status', 'email_message_id', 'email_error', 'email_sent_at'])


def _status(row: Submission) -> HttpResponse:
    return json_response(200, {'emailStatus': row.email_status, 'emailTo': mask_email(row.email)})


@api('PUT')
def document(request: HttpRequest, submission_id: str) -> HttpResponse:
    """(Bearer, application/pdf ≤ 8 MB) Stores the declaration PDF the browser rendered, then emails it to the roster address."""
    row = own_submission(require_session(request), submission_id)
    if row is None:
        return error(404, 'not_found', 'No such submission.')
    if row.pdf_key and row.email_status in DONE:
        return error(409, 'already_sent', 'The document for this submission has already been received and sent.')

    too_large = HttpError(413, 'too_large', 'The PDF is larger than 8 MB.')
    if content_length(request) > MAX_PDF_BYTES:
        raise too_large
    pdf = read_body(request, MAX_PDF_BYTES, too_large)
    if not is_pdf(pdf):
        return error(400, 'invalid_document', 'The document must be a PDF.')

    key = f'submissions/{submission_id}/declaration.pdf'
    put_document(key, pdf)
    row.pdf_key, row.pdf_sha256, row.pdf_bytes, row.document_received_at = key, sha256_hex(pdf), len(pdf), now_ms()
    row.save(update_fields=['pdf_key', 'pdf_sha256', 'pdf_bytes', 'document_received_at'])
    _email(row, pdf)
    return _status(row)


@api('POST')
def resend_email(request: HttpRequest, submission_id: str) -> HttpResponse:
    """(Bearer) Tries the email again from the stored PDF."""
    row = own_submission(require_session(request), submission_id)
    if row is None:
        return error(404, 'not_found', 'No such submission.')
    if not row.pdf_key:
        return error(409, 'no_document', 'The document has not been received yet.')
    if row.email_status in DONE:
        return _status(row)
    pdf = get_document(row.pdf_key)
    if pdf is None:
        return error(409, 'no_document', 'The document could not be read.')
    _email(row, pdf)
    return _status(row)


@api('GET', 'HEAD')
def document_pdf(request: HttpRequest, submission_id: str) -> HttpResponse:
    """(Bearer) The student's own stored PDF: the same file that was emailed."""
    row = own_submission(require_session(request), submission_id)
    pdf = get_document(row.pdf_key) if row and row.pdf_key else None
    if pdf is None:
        return error(404, 'not_found', 'No such document.')
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{attachment_name(row.reference_number)}"'
    response['Cache-Control'] = 'no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; frame-ancestors 'none'"
    return response


@api('GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE')
def not_found(request: HttpRequest, rest: str = '') -> HttpResponse:
    return error(404, 'not_found', 'No such endpoint.')

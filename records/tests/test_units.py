"""Ports of the old functions/ unit tests: tokens, throttle, sign-in parsing, submission validation, email."""
import base64
import io
import json
import re
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
from django.conf import settings
from django.test import SimpleTestCase, TestCase

from records.countries import countries
from records.mailer import DeclarationEmail, attachment_name, build_message, send_declaration_email
from records.models import OutboxEmail
from records.services import generate_reference, iso
from records.terms import TERM_IDS
from records.throttle import Window, next_window
from records.tokens import sign_session, verify_session
from records.validate import Invalid, is_pdf, parse_submission_body, sniff_image
from records.verify import VerifyInput, mask_email, match_student, parse_verify_body

SECRET = 'test-secret-0123456789abcdef0123456789abcdef'
PNG_BYTES = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 0])
PNG = 'data:image/png;base64,' + base64.b64encode(PNG_BYTES).decode()
GOOD = {'nationality': 'VN', 'acceptedTermIds': list(TERM_IDS), 'signature': {'method': 'draw', 'dataUrl': PNG}}


class TokenTests(SimpleTestCase):
    def test_round_trips_the_sid_and_nothing_else(self):
        token = sign_session('abc', SECRET, 60)
        self.assertEqual(len(token.split('.')), 3)
        payload = jwt.decode(token, options={'verify_signature': False})
        self.assertEqual(sorted(payload), ['exp', 'iat', 'sid'])
        self.assertEqual(verify_session(token, SECRET), 'abc')

    def test_rejects_a_tampered_token_a_wrong_secret_and_an_expired_token(self):
        token = sign_session('abc', SECRET, 60)
        self.assertIsNone(verify_session(token[:-2] + 'xx', SECRET))
        self.assertIsNone(verify_session(token, 'another-secret-another-secret-another'))
        self.assertIsNone(verify_session(sign_session('abc', SECRET, -1), SECRET))
        self.assertIsNone(verify_session('not.a.token', SECRET))
        none_alg = jwt.encode({'sid': 'abc', 'iat': 0, 'exp': 2**31}, key=None, algorithm='none')
        self.assertIsNone(verify_session(none_alg, SECRET))


class ThrottleTests(SimpleTestCase):
    W = 900

    def test_starts_a_window_on_the_first_attempt(self):
        d = next_window(None, 1000, 5, self.W)
        self.assertEqual((d.allowed, d.row), (True, Window(1000, 1)))

    def test_counts_within_the_window_and_blocks_past_the_limit(self):
        d = next_window(None, 1000, 5, self.W)
        for i in range(4):
            d = next_window(d.row, 1000 + i, 5, self.W)
        self.assertTrue(d.allowed)
        self.assertEqual(d.row.count, 5)
        blocked = next_window(d.row, 1010, 5, self.W)
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.retry_after, 890)
        self.assertEqual(blocked.row.count, 6)

    def test_resets_once_the_window_has_passed(self):
        d = next_window(Window(1000, 99), 1000 + self.W, 5, self.W)
        self.assertEqual((d.allowed, d.row), (True, Window(1900, 1)))


ROSTER = SimpleNamespace(passport_number='TEST0001', full_name='Eyad Salem', email='s202368990@kfupm.edu.sa', status='active')


class VerifyTests(SimpleTestCase):
    def test_normalises_the_three_checked_fields(self):
        self.assertEqual(
            parse_verify_body({'passportNumber': ' test0001 ', 'fullName': '  eyad   salem ', 'email': 'S202368990@KFUPM.edu.sa '}),
            VerifyInput('TEST0001', 'eyad salem', 's202368990@kfupm.edu.sa'),
        )

    def test_rejects_missing_or_malformed_input(self):
        for bad in [
            {},
            {'passportNumber': 'TEST0001'},
            {'passportNumber': 'TEST0001', 'fullName': 'x y', 'email': 'nope'},
            {'passportNumber': 'A1', 'fullName': 'x y', 'email': 'a@b.co'},
            {'passportNumber': 1, 'fullName': 3, 'email': 4},
            None,
            [],
        ]:
            with self.subTest(bad=bad):
                self.assertIsNone(parse_verify_body(bad))

    def test_ignores_a_phone_number_or_nationality_sent_along(self):
        out = parse_verify_body({'passportNumber': 'TEST0001', 'fullName': 'Eyad Salem', 'email': 'a@b.co', 'phoneNumber': '+1', 'nationality': 'SA'})
        self.assertEqual(out, VerifyInput('TEST0001', 'eyad salem', 'a@b.co'))

    def test_matches_when_passport_email_and_name_agree(self):
        typed = VerifyInput('TEST0001', 'Eyad Salem', 's202368990@kfupm.edu.sa')
        self.assertTrue(match_student(typed, ROSTER))
        self.assertTrue(match_student(VerifyInput('TEST0001', 'SALEM EYAD', typed.email), ROSTER))
        for field, t in [
            ('passport', VerifyInput('TEST0009', typed.name, typed.email)),
            ('email', VerifyInput(typed.passport, typed.name, 'other@kfupm.edu.sa')),
            ('name', VerifyInput(typed.passport, 'Eyad Salim', typed.email)),
        ]:
            with self.subTest(field=field):
                self.assertFalse(match_student(t, ROSTER))
        self.assertFalse(match_student(typed, SimpleNamespace(**{**vars(ROSTER), 'status': 'withdrawn'})))
        self.assertFalse(match_student(typed, None))

    def test_mask_email_keeps_the_first_letter_and_the_domain(self):
        self.assertEqual(mask_email('s202368990@kfupm.edu.sa'), 's•••@kfupm.edu.sa')
        self.assertEqual(mask_email('a@b.co'), 'a•••@b.co')
        self.assertEqual(mask_email('nobody'), '•••')


class SharedDataTests(SimpleTestCase):
    def test_term_ids_match_the_apps_list_exactly(self):
        schema = (Path(settings.BASE_DIR) / 'src' / 'lib' / 'termsSchema.ts').read_text(encoding='utf-8')
        block = re.search(r'TERM_IDS = \[(.*?)\] as const', schema, re.S).group(1)
        self.assertEqual(tuple(re.findall(r"'([^']+)'", block)), TERM_IDS)
        terms = json.loads((Path(settings.BASE_DIR) / 'src' / 'data' / 'compliance-terms.json').read_text(encoding='utf-8'))
        self.assertEqual(tuple(t['id'] for t in terms['terms']), TERM_IDS)

    def test_reads_every_country_from_the_browsers_list(self):
        text = Path(settings.COUNTRIES_FILE).read_text(encoding='utf-8')
        self.assertEqual(len(countries()), len(re.findall(r"^\s*\['[A-Z]{2}'", text, re.M)))
        self.assertGreater(len(countries()), 190)
        self.assertEqual(countries()['SA'], 'Saudi Arabia')
        self.assertEqual(countries()['VN'], 'Vietnam')


class ValidateTests(SimpleTestCase):
    def test_accepts_a_complete_submission_and_decodes_the_signature(self):
        r = parse_submission_body(GOOD)
        self.assertEqual(r.signature.content_type, 'image/png')
        self.assertEqual(len(r.signature.data), 12)
        self.assertEqual(r.accepted_term_ids, TERM_IDS)
        self.assertEqual(r.nationality, 'Vietnam')  # the code becomes the country name

    def test_rejects(self):
        ids = list(TERM_IDS)
        cases = [
            ('four ids', {**GOOD, 'acceptedTermIds': ids[:4]}, 'five terms'),
            ('wrong order', {**GOOD, 'acceptedTermIds': ids[::-1]}, 'five terms'),
            ('a duplicate instead of the fifth', {**GOOD, 'acceptedTermIds': [*ids[:4], 'saudi-laws']}, 'five terms'),
            ('an unknown nationality', {**GOOD, 'nationality': 'XX'}, 'nationality'),
            ('a country name instead of its code', {**GOOD, 'nationality': 'Vietnam'}, 'nationality'),
            ('no nationality', {'acceptedTermIds': ids, 'signature': GOOD['signature']}, 'nationality'),
            ('an SVG', {**GOOD, 'signature': {'method': 'upload', 'dataUrl': 'data:image/svg+xml;base64,PHN2Zz4='}}, 'PNG or JPEG data URL'),
            ('HTML labelled as PNG', {**GOOD, 'signature': {'method': 'upload', 'dataUrl': 'data:image/png;base64,' + base64.b64encode(b'<html>').decode()}}, 'not a valid PNG'),
            ('a JPEG label on PNG bytes', {**GOOD, 'signature': {'method': 'upload', 'dataUrl': PNG.replace('image/png', 'image/jpeg')}}, 'not a valid PNG'),
            ('an https URL', {**GOOD, 'signature': {'method': 'upload', 'dataUrl': 'https://evil.example/x.png'}}, 'data URL'),
            ('a trailing newline', {**GOOD, 'signature': {'method': 'upload', 'dataUrl': PNG + '\n'}}, 'data URL'),
            ('an unknown method', {**GOOD, 'signature': {'method': 'typed', 'dataUrl': PNG}}, 'method'),
            ('no body', None, 'object'),
        ]
        for name, body, msg in cases:
            with self.subTest(name), self.assertRaisesRegex(Invalid, msg):
                parse_submission_body(body)

    def test_rejects_an_image_over_2_mb(self):
        big = PNG_BYTES[:8] + bytes(2 * 1024 * 1024)
        with self.assertRaisesRegex(Invalid, '2 MB'):
            parse_submission_body({**GOOD, 'signature': {'method': 'upload', 'dataUrl': 'data:image/png;base64,' + base64.b64encode(big).decode()}})

    def test_magic_bytes_only(self):
        self.assertEqual(sniff_image(bytes([0xFF, 0xD8, 0xFF, 0xE0])), 'image/jpeg')
        self.assertIsNone(sniff_image(bytes([1, 2, 3, 4, 5, 6, 7, 8])))
        self.assertTrue(is_pdf(b'%PDF-1.7 ...'))
        self.assertFalse(is_pdf(b'<html>%PDF'))

    def test_reference_numbers(self):
        a = generate_reference(datetime(2026, 11, 2, tzinfo=timezone.utc))
        b = generate_reference(datetime(2026, 11, 2, tzinfo=timezone.utc))
        self.assertRegex(a, r'^PACF-2026-[A-HJ-NP-Z2-9]{6}$')
        self.assertNotEqual(a, b)

    def test_iso_matches_javascripts_toISOString(self):
        self.assertEqual(iso(datetime(2026, 11, 2, 8, 15, 0, 123456, tzinfo=timezone.utc)), '2026-11-02T08:15:00.123Z')


PDF = b'%PDF-1.7 fake'
MAIL = DeclarationEmail(to='eyadsalem139@gmail.com', full_name='Eyad Salem', reference_number='PACF-2026-ABCDEF', submitted_at=datetime(2026, 11, 2, 8, 15, tzinfo=timezone.utc), pdf=PDF, submission_id='sub-1')


def cfg(**over):
    base = {'EMAIL_FROM': 'KFUPM Student Affairs <onboarding@resend.dev>', 'EMAIL_REPLY_TO': 'eyadsalem139@gmail.com', 'EMAIL_BCC': '', 'EMAIL_MODE': 'log', 'RESEND_API_KEY': ''}
    return SimpleNamespace(**{**base, **over})


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class EmailTests(TestCase):
    def test_addresses_the_roster_email_names_the_reference_attaches_the_pdf(self):
        msg = build_message(MAIL, cfg())
        self.assertEqual(msg.to, ['eyadsalem139@gmail.com'])
        self.assertEqual(msg.reply_to, 'eyadsalem139@gmail.com')
        self.assertEqual(msg.bcc, [])
        self.assertEqual(msg.subject, 'Your signed Pre-Arrival Compliance Form (PACF-2026-ABCDEF)')
        self.assertIn('Dear Eyad Salem,', msg.text)
        self.assertIn('PACF-2026-ABCDEF', msg.text)
        self.assertIn('2 November 2026 at 11:15 GMT+3', msg.text)  # Riyadh time, zone shown
        self.assertEqual(msg.attachment_name, 'KFUPM-PACF-PACF-2026-ABCDEF.pdf')
        self.assertEqual(attachment_name('PACF-2026-ABCDEF'), 'KFUPM-PACF-PACF-2026-ABCDEF.pdf')

    def test_signs_off_as_the_deanship_and_copies_a_deanship_mailbox_when_configured(self):
        msg = build_message(MAIL, cfg(EMAIL_BCC='records@example.org'))
        self.assertIn('Deanship of Student Affairs', msg.text)
        self.assertNotIn('International Students Office', msg.text)
        self.assertEqual(msg.bcc, ['records@example.org'])

    def test_log_mode_writes_the_outbox_row_with_the_attachment_hash_and_size(self):
        self.assertEqual(send_declaration_email(MAIL, cfg()).status, 'logged')
        row = OutboxEmail.objects.get()
        self.assertEqual(row.to_address, 'eyadsalem139@gmail.com')
        self.assertEqual(row.attachment_name, 'KFUPM-PACF-PACF-2026-ABCDEF.pdf')
        self.assertRegex(row.attachment_sha256, r'^[0-9a-f]{64}$')
        self.assertEqual(row.attachment_bytes, len(PDF))

    def test_resend_mode_posts_the_message_with_a_base64_attachment(self):
        seen = {}

        def opener(request, timeout):
            seen['url'], seen['auth'], seen['body'] = request.full_url, request.get_header('Authorization'), json.loads(request.data)
            return FakeResponse(b'{"id":"msg_123"}')

        r = send_declaration_email(MAIL, cfg(EMAIL_MODE='resend', RESEND_API_KEY='re_test'), opener)
        self.assertEqual((r.status, r.message_id), ('sent', 'msg_123'))
        self.assertEqual(seen['url'], 'https://api.resend.com/emails')
        self.assertEqual(seen['auth'], 'Bearer re_test')
        self.assertEqual(seen['body']['to'], ['eyadsalem139@gmail.com'])
        self.assertEqual(seen['body']['attachments'][0]['content'], base64.b64encode(PDF).decode())
        self.assertFalse(OutboxEmail.objects.exists())

    def test_resend_errors_and_missing_keys_become_failed_and_never_raise(self):
        def rejected(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 422, 'Unprocessable', {}, io.BytesIO(b'{"message":"validation_error"}'))

        def down(request, timeout):
            raise urllib.error.URLError('ECONNRESET')

        on = cfg(EMAIL_MODE='resend', RESEND_API_KEY='re_test')
        self.assertEqual(send_declaration_email(MAIL, on, rejected).error, 'resend 422: {"message":"validation_error"}')
        self.assertEqual(send_declaration_email(MAIL, cfg(EMAIL_MODE='resend')).status, 'failed')
        r = send_declaration_email(MAIL, on, down)
        self.assertEqual((r.status, r.error), ('failed', 'ECONNRESET'))

    def test_smtp_mode_sends_through_djangos_mail_settings(self):
        from django.core import mail

        r = send_declaration_email(MAIL, cfg(EMAIL_MODE='smtp'))  # the test runner swaps in the in-memory backend
        self.assertEqual(r.status, 'sent')
        [sent] = mail.outbox
        self.assertEqual(sent.to, ['eyadsalem139@gmail.com'])
        self.assertEqual(sent.attachments[0][0], 'KFUPM-PACF-PACF-2026-ABCDEF.pdf')
        self.assertEqual(sent.extra_headers['Message-ID'], r.message_id)

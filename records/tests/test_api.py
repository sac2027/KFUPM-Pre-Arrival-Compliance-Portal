"""The HTTP contract the browser relies on (src/services/*.ts), end to end through Django."""
import base64
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timedelta

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone

from records.models import OutboxEmail, SignInSession, Submission, VerifyAttempt
from records.terms import TERM_IDS
from roster.models import Student

PNG = 'data:image/png;base64,' + base64.b64encode(bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 0])).decode()
PDF = b'%PDF-1.7\n' + b'x' * 20_000
EYAD = {'passportNumber': 'TEST0001', 'fullName': 'Eyad Salem', 'email': 'S202368990@kfupm.edu.sa'}
ANAS = {'passportNumber': 'TEST0004', 'fullName': 'Anas Ammari', 'email': 'anas.ammari@kfupm.edu.sa'}


def body(**over):
    return {'nationality': 'SA', 'acceptedTermIds': list(TERM_IDS), 'signature': {'method': 'draw', 'dataUrl': PNG}, **over}


class ApiTestCase(TestCase):
    databases = {'default', 'roster'}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._docs = tempfile.mkdtemp()
        storages = {'documents': {'BACKEND': 'django.core.files.storage.FileSystemStorage', 'OPTIONS': {'location': cls._docs, 'allow_overwrite': True}}}
        cls._override = override_settings(STORAGES={**settings.STORAGES, **storages}, EMAIL_MODE='log')
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls._docs, ignore_errors=True)
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        Student.objects.create(passport_number='TEST0001', full_name='Eyad Salem', email='s202368990@kfupm.edu.sa', nationality='Saudi Arabia')
        Student.objects.create(passport_number='TEST0004', full_name='Anas Ammari', email='anas.ammari@kfupm.edu.sa')
        Student.objects.create(passport_number='E2E00005', full_name='Withdrawn Student', email='w@example.org', status='withdrawn')

    def post_json(self, url, data, token=None, **extra):
        if token:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        return self.client.post(url, json.dumps(data), content_type='application/json', **extra)

    def sign_in(self, who=EYAD) -> str:
        res = self.post_json('/api/verify', who)
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()['token']

    def submit(self, token) -> dict:
        res = self.post_json('/api/submissions', body(), token)
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()

    def put_pdf(self, token, sub_id, data=PDF):
        return self.client.put(f'/api/submissions/{sub_id}/document', data, content_type='application/pdf', HTTP_AUTHORIZATION=f'Bearer {token}')


class HealthTests(ApiTestCase):
    def test_every_store_answers_and_the_response_is_hardened(self):
        res = self.client.get('/api/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'ok': True, 'roster': True, 'records': True, 'documents': True})
        self.assertIn("default-src 'none'", res['Content-Security-Policy'])
        self.assertEqual(res['Cache-Control'], 'no-store')

    def test_unknown_endpoints_and_methods_answer_in_json(self):
        self.assertEqual(self.client.get('/api/nope').json()['code'], 'not_found')
        res = self.client.get('/api/verify')
        self.assertEqual(res.status_code, 405)
        self.assertEqual(res.json()['code'], 'method_not_allowed')


class VerifyApiTests(ApiTestCase):
    def test_a_full_match_returns_a_session_with_the_roster_name_a_masked_email_and_a_token(self):
        res = self.post_json('/api/verify', EYAD)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['session']['student'], {'fullName': 'Eyad Salem', 'email': 's•••@kfupm.edu.sa', 'passportLast4': '0001'})
        self.assertRegex(data['session']['sessionId'], r'^[0-9a-f-]{36}$')
        issued = datetime.fromisoformat(data['session']['issuedAt'].replace('Z', '+00:00'))
        expires = datetime.fromisoformat(data['session']['expiresAt'].replace('Z', '+00:00'))
        self.assertEqual(expires - issued, timedelta(minutes=30))
        self.assertEqual(len(data['token'].split('.')), 3)
        self.assertNotIn('TEST0001', res.content.decode())
        self.assertNotIn('TEST0001', data['token'])

    def test_any_mismatch_an_unknown_passport_or_a_withdrawn_student_gets_the_same_answer(self):
        bodies = set()
        for case in [{**EYAD, 'email': 'someone.else@kfupm.edu.sa'}, {**EYAD, 'fullName': 'Eyad Salim'}, {**EYAD, 'passportNumber': 'NOPE9999'}, {'passportNumber': 'E2E00005', 'fullName': 'Withdrawn Student', 'email': 'w@example.org'}]:
            res = self.post_json('/api/verify', case)
            self.assertEqual(res.status_code, 401)
            bodies.add(res.content)
        self.assertEqual(len(bodies), 1)
        self.assertEqual(json.loads(bodies.pop())['code'], 'no_match')
        self.assertEqual(self.post_json('/api/verify', {'passportNumber': 'TEST0001'}).status_code, 400)
        self.assertEqual(self.client.post('/api/verify', 'not json', content_type='application/json').status_code, 400)
        self.assertEqual(self.post_json('/api/verify', {**EYAD, 'phoneNumber': '+1', 'nationality': 'JP'}).status_code, 200)

    def test_the_sixth_failure_for_one_passport_is_throttled_and_successes_never_count(self):
        for _ in range(8):
            self.assertEqual(self.post_json('/api/verify', EYAD).status_code, 200)
        wrong = {**EYAD, 'passportNumber': 'THROTTLE01'}
        statuses = [self.post_json('/api/verify', wrong).status_code for _ in range(5)]
        self.assertEqual(statuses, [401] * 5)
        sixth = self.post_json('/api/verify', wrong)
        self.assertEqual(sixth.status_code, 429)
        self.assertEqual(sixth.json()['code'], 'too_many_attempts')
        self.assertGreater(int(sixth['Retry-After']), 0)
        self.assertEqual(self.post_json('/api/verify', EYAD).status_code, 200)

    def test_the_ip_counter_is_hashed_and_a_success_clears_the_passport_counter(self):
        self.post_json('/api/verify', {**EYAD, 'fullName': 'Eyad Salim'})
        keys = set(VerifyAttempt.objects.values_list('key', flat=True))
        self.assertIn('p:TEST0001', keys)
        [ip_key] = [k for k in keys if k.startswith('ip:')]
        self.assertRegex(ip_key, r'^ip:[0-9a-f]{32}$')
        self.post_json('/api/verify', EYAD)
        self.assertFalse(VerifyAttempt.objects.filter(key='p:TEST0001').exists())

    @override_settings(CLIENT_IP_HEADER='HTTP_X_FORWARDED_FOR')
    def test_behind_a_trusted_proxy_each_student_ip_is_counted_separately(self):
        wrong = {**EYAD, 'fullName': 'Nobody Here', 'passportNumber': 'IPTEST001'}
        self.post_json('/api/verify', wrong, HTTP_X_FORWARDED_FOR='spoofed, 10.0.0.1')
        self.post_json('/api/verify', {**wrong, 'passportNumber': 'IPTEST002'}, HTTP_X_FORWARDED_FOR='10.0.0.2')
        self.assertEqual(VerifyAttempt.objects.filter(key__startswith='ip:').count(), 2)


class SubmissionApiTests(ApiTestCase):
    def test_records_the_declaration_for_the_student_the_session_belongs_to_once(self):
        token = self.sign_in()
        r = self.submit(token)
        self.assertRegex(r['id'], r'^[0-9a-f-]{36}$')
        self.assertRegex(r['referenceNumber'], r'^PACF-\d{4}-[A-HJ-NP-Z2-9]{6}$')
        self.assertRegex(r['submittedAt'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$')
        row = Submission.objects.get(reference_number=r['referenceNumber'])
        self.assertEqual(row.full_name, 'Eyad Salem')  # from the roster, not the request
        self.assertEqual(row.email, 's202368990@kfupm.edu.sa')
        self.assertEqual(row.passport_last4, '0001')
        self.assertEqual(row.nationality, 'Saudi Arabia')
        self.assertEqual(row.accepted_term_ids, json.dumps(list(TERM_IDS), separators=(',', ':')))
        self.assertEqual(row.signature_key, f'submissions/{r["id"]}/signature.png')
        self.assertEqual(row.email_status, 'pending')
        self.assertNotIn('TEST0001', json.dumps({f.name: str(getattr(row, f.name)) for f in Submission._meta.fields}))
        self.assertEqual(SignInSession.objects.get(submission_id=r['id']).passport_number, 'TEST0001')
        self.assertEqual(self.post_json('/api/submissions', body(), token).status_code, 409)

    def test_refuses_without_a_session_with_a_tampered_or_expired_token_four_terms_an_svg_or_no_nationality(self):
        self.assertEqual(self.post_json('/api/submissions', body()).status_code, 401)
        token = self.sign_in(ANAS)
        self.assertEqual(self.post_json('/api/submissions', body(), token[:-3] + 'abc').status_code, 401)
        four = self.post_json('/api/submissions', body(acceptedTermIds=list(TERM_IDS[:4])), token)
        self.assertEqual((four.status_code, four.json()['code']), (400, 'invalid_submission'))
        svg = self.post_json('/api/submissions', body(signature={'method': 'upload', 'dataUrl': 'data:image/svg+xml;base64,PHN2Zz4='}), token)
        self.assertEqual(svg.status_code, 400)
        for nationality in [None, '', 'XX', 'Saudi Arabia']:
            bad = self.post_json('/api/submissions', body(nationality=nationality), token)
            self.assertEqual(bad.status_code, 400, nationality)
            self.assertIn('nationality', bad.json()['message'])
        self.assertEqual(self.post_json('/api/submissions', body(), token).status_code, 201)  # still unused after rejections

        expired = self.sign_in(EYAD)
        SignInSession.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        res = self.post_json('/api/submissions', body(), expired)
        self.assertEqual((res.status_code, res.json()['code']), (401, 'session_expired'))

    def test_a_body_over_3_mb_is_refused(self):
        token = self.sign_in()
        res = self.post_json('/api/submissions', body(padding='x' * (3 * 1024 * 1024)), token)
        self.assertEqual((res.status_code, res.json()['code']), (413, 'too_large'))


class DocumentApiTests(ApiTestCase):
    def test_the_pdf_is_stored_emailed_and_the_download_is_the_identical_file(self):
        token = self.sign_in()
        r = self.submit(token)
        res = self.put_pdf(token, r['id'])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'emailStatus': 'logged', 'emailTo': 's•••@kfupm.edu.sa'})
        row = Submission.objects.get(id=r['id'])
        self.assertEqual(row.pdf_key, f'submissions/{r["id"]}/declaration.pdf')
        self.assertEqual(row.pdf_sha256, hashlib.sha256(PDF).hexdigest())
        self.assertEqual(row.pdf_bytes, len(PDF))
        self.assertIsNotNone(row.email_sent_at)
        mail = OutboxEmail.objects.get(submission_id=r['id'])
        self.assertEqual(mail.to_address, 's202368990@kfupm.edu.sa')
        self.assertIn(r['referenceNumber'], mail.subject)
        self.assertEqual(mail.attachment_name, f'KFUPM-PACF-{r["referenceNumber"]}.pdf')
        self.assertEqual(mail.attachment_sha256, row.pdf_sha256)
        self.assertIn('Dear Eyad Salem,', mail.text_body)

        dl = self.client.get(f'/api/submissions/{r["id"]}/document.pdf', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.content, PDF)
        self.assertEqual(dl['Content-Type'], 'application/pdf')
        self.assertEqual(dl['Content-Disposition'], f'attachment; filename="KFUPM-PACF-{r["referenceNumber"]}.pdf"')
        self.assertEqual(dl['Cache-Control'], 'no-store')

        self.assertEqual(self.put_pdf(token, r['id']).status_code, 409)  # already received and sent
        again = self.client.post(f'/api/submissions/{r["id"]}/resend-email', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(again.json()['emailStatus'], 'logged')
        self.assertEqual(OutboxEmail.objects.count(), 1)  # nothing sent twice

    def test_the_stored_pdf_can_only_be_reached_with_the_session_that_made_it(self):
        token = self.sign_in(ANAS)
        r = self.submit(token)
        self.put_pdf(token, r['id'])
        url = f'/api/submissions/{r["id"]}/document.pdf'
        self.assertEqual(self.client.get(url).status_code, 401)
        other = self.sign_in(EYAD)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION=f'Bearer {other}').status_code, 404)
        self.assertEqual(self.put_pdf(other, r['id']).status_code, 404)
        self.assertEqual(self.client.post(f'/api/submissions/{r["id"]}/resend-email', HTTP_AUTHORIZATION=f'Bearer {other}').status_code, 404)

    def test_only_a_real_pdf_under_8_mb_is_accepted(self):
        token = self.sign_in()
        r = self.submit(token)
        res = self.put_pdf(token, r['id'], b'<html>not a pdf</html>')
        self.assertEqual((res.status_code, res.json()['code']), (400, 'invalid_document'))
        res = self.put_pdf(token, r['id'], b'%PDF' + bytes(8 * 1024 * 1024))
        self.assertEqual((res.status_code, res.json()['code']), (413, 'too_large'))

    def test_a_failed_email_can_be_retried_and_a_new_upload_replaces_the_file(self):
        token = self.sign_in()
        r = self.submit(token)
        resend = self.client.post(f'/api/submissions/{r["id"]}/resend-email', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual((resend.status_code, resend.json()['code']), (409, 'no_document'))
        with override_settings(EMAIL_MODE='resend', RESEND_API_KEY=''):
            failed = self.put_pdf(token, r['id'])
        self.assertEqual(failed.json()['emailStatus'], 'failed')
        self.assertEqual(Submission.objects.get(id=r['id']).email_error, 'RESEND_API_KEY is not set')
        newer = PDF + b'2'
        self.assertEqual(self.put_pdf(token, r['id'], newer).json()['emailStatus'], 'logged')
        dl = self.client.get(f'/api/submissions/{r["id"]}/document.pdf', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(dl.content, newer)
        row = Submission.objects.get(id=r['id'])
        self.assertIsNone(row.email_error)

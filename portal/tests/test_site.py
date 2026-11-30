"""The app shell and its files are served with exactly the rules in public/_headers."""
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from portal.headers import headers_for, parse_headers_file, site_rules

SAMPLE = """
# comment
/*
  X-Test: one
  Cache-Control: no-cache
/assets/*
  Cache-Control: immutable
"""


class HeadersFileTests(SimpleTestCase):
    def test_parses_rules_and_joins_a_header_set_by_two_matching_rules(self):
        rules = parse_headers_file(SAMPLE)
        self.assertEqual(headers_for('/', rules), {'X-Test': 'one', 'Cache-Control': 'no-cache'})
        self.assertEqual(headers_for('/assets/a.js', rules), {'X-Test': 'one', 'Cache-Control': 'no-cache, immutable'})

    def test_the_real_file_has_the_strict_policy_and_the_cache_rules(self):
        rules = site_rules()
        root = headers_for('/', rules)
        self.assertIn("script-src 'self'", root['Content-Security-Policy'])
        self.assertNotIn('Cache-Control', root)
        self.assertIn('immutable', headers_for('/assets/index.js', rules)['Cache-Control'])
        self.assertIn('max-age=604800', headers_for('/fonts/x.otf', rules)['Cache-Control'])


class SpaTests(SimpleTestCase):
    def setUp(self):
        self.dist = tempfile.TemporaryDirectory()
        Path(self.dist.name, 'index.html').write_text('<!doctype html><title>app</title>', encoding='utf-8')
        self.override = override_settings(FRONTEND_DIST=Path(self.dist.name))
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self.dist.cleanup()

    def test_the_app_shell_answers_every_page_path_with_the_site_headers(self):
        for path in ['/', '/?data=worst', '/some/page']:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertContains(res, '<title>app</title>')
            self.assertIn("default-src 'self'", res['Content-Security-Policy'])
            self.assertEqual(res['X-Frame-Options'], 'DENY')
            self.assertEqual(res['Referrer-Policy'], 'no-referrer')
            self.assertEqual(res['Cache-Control'], 'public, max-age=0, must-revalidate')

    def test_a_missing_file_is_a_404_not_the_app(self):
        self.assertEqual(self.client.get('/assets/missing-1234.js').status_code, 404)

    def test_only_get_and_head(self):
        self.assertEqual(self.client.post('/').status_code, 405)

    def test_explains_a_missing_build(self):
        with override_settings(FRONTEND_DIST=Path(self.dist.name, 'nowhere')):
            res = self.client.get('/')
        self.assertEqual(res.status_code, 503)
        self.assertContains(res, 'npm run build', status_code=503)

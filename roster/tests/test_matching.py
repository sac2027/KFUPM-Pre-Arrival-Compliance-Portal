from django.test import SimpleTestCase

from roster.matching import name_key, names_match, normalise_email, normalise_passport


class NormaliseTests(SimpleTestCase):
    def test_passport_upper_cases_and_keeps_letters_and_digits_only(self):
        self.assertEqual(normalise_passport(' test-0001 '), 'TEST0001')
        self.assertEqual(normalise_passport('n١٢٣٤٥٦٧'), 'N1234567')  # Arabic-Indic digits
        self.assertEqual(normalise_passport('p۱۲۳۴۵'), 'P12345')  # Extended (Persian) digits

    def test_email_lower_cases_and_trims(self):
        self.assertEqual(normalise_email('  Mai@Example.COM '), 'mai@example.com')


class NameTests(SimpleTestCase):
    def test_keys_a_name_into_comparable_tokens(self):
        self.assertEqual(name_key('Mai Nguyễn'), ['mai', 'nguyen'])
        self.assertEqual(name_key("Seán O'Brien-Ó Súilleabháin"), ['sean', "o'brien", 'o', 'suilleabhain'])
        self.assertEqual(name_key('  SARA   AHMED  '), ['sara', 'ahmed'])

    def test_matches(self):
        for a, b in [
            ('Mai Nguyễn', 'NGUYEN THI MAI'),
            ('Sara Alqahtani', 'Sara Ahmed Alqahtani'),
            ('anas ammari', 'Anas Ammari'),
            ('Eyad Salem', 'Eyad Salem'),
            ('محمد عبدالله', 'عبدالله محمد'),
        ]:
            with self.subTest(a=a, b=b):
                self.assertTrue(names_match(a, b))

    def test_does_not_match(self):
        for a, b in [
            ('Mai Nguyen', 'Mai Tran'),
            ('Sara', 'Sara Ahmed Alqahtani'),  # one token is not enough when the roster has three
            ('Eyad Salem', 'Eyad Salim'),
            ('', 'Eyad Salem'),
        ]:
            with self.subTest(a=a, b=b):
                self.assertFalse(names_match(a, b))

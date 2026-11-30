import io
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from roster.csv_import import parse_roster_csv
from roster.models import Student

HEADER = 'passport_number,full_name,email,nationality,program,intake_term,status'


class ParseRosterCsvTests(TestCase):
    databases = {'default', 'roster'}

    def test_parses_and_normalises_good_rows(self):
        rows, errors = parse_roster_csv(f'{HEADER}\n test0001 , Eyad Salem , S202368990@KFUPM.edu.sa ,,,,')
        self.assertEqual(errors, [])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r.passport_number, r.full_name, r.email, r.nationality, r.program, r.intake_term, r.status), ('TEST0001', 'Eyad Salem', 's202368990@kfupm.edu.sa', None, None, None, 'active'))

    def test_reports_each_bad_row_with_its_line_number_and_keeps_the_good_ones(self):
        text = '\n'.join(
            [HEADER, 'A1,Too Short,a@b.co,,,,', 'TEST0003,Bad Mail,not-an-email,,,,', 'TEST0004,Good Row,ok@example.org,,,,', 'TEST0004,Dup,dup@example.org,,,,', 'TEST0006,Bad Status,s@example.org,,,,graduated']
        )
        rows, errors = parse_roster_csv(text)
        self.assertEqual([r.passport_number for r in rows], ['TEST0004'])
        self.assertEqual(
            errors,
            [
                'line 2: passport_number must be 5-20 letters and digits',
                'line 3: email is not valid',
                'line 5: duplicate passport_number TEST0004',
                'line 6: status must be active or withdrawn',
            ],
        )

    def test_handles_quotes_crlf_and_a_byte_order_mark(self):
        rows, errors = parse_roster_csv(f'﻿{HEADER}\r\nTEST0001,"Salem, Eyad ""E""",a@b.co,,,,\r\n')
        self.assertEqual(errors, [])
        self.assertEqual(rows[0].full_name, 'Salem, Eyad "E"')

    def test_rejects_a_file_with_the_wrong_header(self):
        self.assertRegex(parse_roster_csv('name,email\nx,y')[1][0], 'header')

    def test_reads_the_checked_in_test_roster(self):
        rows, errors = parse_roster_csv((Path(settings.BASE_DIR) / 'data' / 'roster.sample.csv').read_text(encoding='utf-8'))
        self.assertEqual(errors, [])
        self.assertEqual([r.email for r in rows], ['s202368990@kfupm.edu.sa', 'eyadsalem139@gmail.com', 'sac@kfupm.edu.sa', 'anas.ammari@kfupm.edu.sa'])
        self.assertEqual([r.passport_number for r in rows], ['TEST0001', 'TEST0002', 'TEST0003', 'TEST0004'])


class ImportCommandTests(TestCase):
    databases = {'default', 'roster'}

    def test_upserts_by_passport_number_into_the_roster_database(self):
        with tempfile.TemporaryDirectory() as d:
            first, second = Path(d, 'a.csv'), Path(d, 'b.csv')
            first.write_text(f"{HEADER}\nTEST0001,O'Brien Eyad,a@b.co,,,,\n", encoding='utf-8')
            second.write_text(f'{HEADER}\ntest0001,Eyad Salem,NEW@b.co,Saudi Arabia,,,withdrawn\n', encoding='utf-8')
            call_command('import_roster', str(first), stdout=io.StringIO())
            self.assertEqual(Student.objects.get(pk='TEST0001').full_name, "O'Brien Eyad")
            call_command('import_roster', str(second), stdout=io.StringIO())
        s = Student.objects.using('roster').get(pk='TEST0001')
        self.assertEqual((s.full_name, s.email, s.nationality, s.status), ('Eyad Salem', 'new@b.co', 'Saudi Arabia', 'withdrawn'))
        self.assertEqual(Student.objects.count(), 1)

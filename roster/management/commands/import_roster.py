"""
Import (or update) students from a CSV into the roster database.
    python manage.py import_roster data/roster.sample.csv
Columns: passport_number,full_name,email,nationality,program,intake_term,status
Rows with problems are listed and skipped; good rows are upserted by passport number.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from roster.csv_import import parse_roster_csv, upsert


class Command(BaseCommand):
    help = 'Import or update roster students from one or more CSV files.'

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+', help='CSV file(s) with the roster header')

    def handle(self, *args, files, **options):
        total, skipped = 0, 0
        for file in files:
            path = Path(file)
            if not path.is_file():
                raise CommandError(f'{file}: no such file')
            rows, errors = parse_roster_csv(path.read_text(encoding='utf-8'))
            for e in errors:
                self.stderr.write(f'✖ {file}: {e}')
            if not rows:
                raise CommandError(f'{file}: no valid rows; nothing imported.')
            total += upsert(rows)
            skipped += len(errors)
        self.stdout.write(self.style.SUCCESS(f'✔ {total} student(s) imported' + (f', {skipped} row(s) skipped' if skipped else '')))
        if skipped:
            raise SystemExit(1)

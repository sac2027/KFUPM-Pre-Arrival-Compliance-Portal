"""
Runs one SQL statement against a database and prints the result, the way `wrangler d1 execute` did.
    python manage.py sql "SELECT reference_number, email_status FROM submissions"          (records)
    python manage.py sql --database roster "SELECT count(*) FROM students"
    python manage.py sql --json "..."                                                     (rows as a JSON array)
For administrators and the end-to-end tests. It has the same power as `manage.py dbshell`.
"""
import json

from django.core.management.base import BaseCommand
from django.db import connections, transaction


class Command(BaseCommand):
    help = 'Run one SQL statement against the records (default) or roster database.'

    def add_arguments(self, parser):
        parser.add_argument('statement')
        parser.add_argument('--database', default='default', help='default (records) or roster')
        parser.add_argument('--json', action='store_true', help='print rows as a JSON array of objects')

    def handle(self, *args, statement, database, json: bool, **options):
        with transaction.atomic(using=database), connections[database].cursor() as cursor:
            cursor.execute(statement)
            if cursor.description is None:
                self.stdout.write(f'{cursor.rowcount} row(s) affected' if not json else '[]')
                return
            columns = [c[0] for c in cursor.description]
            rows = [dict(zip(columns, r)) for r in cursor.fetchall()]
        if json:
            self.stdout.write(_dumps(rows))
        else:
            self.stdout.write('\t'.join(columns))
            for r in rows:
                self.stdout.write('\t'.join('' if v is None else str(v) for v in r.values()))


def _dumps(rows) -> str:
    return json.dumps(rows, ensure_ascii=False, default=str)

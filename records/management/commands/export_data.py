"""
Full export of the data: both databases as JSON fixtures and every file in the documents store.
    python manage.py export_data                → ./export/
    python manage.py export_data --out /secure  → another folder
The result contains passport numbers and signatures: store it encrypted and delete it when done.
"""
import shutil
from datetime import datetime, timezone
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand

from records.services import documents


class Command(BaseCommand):
    help = 'Export the roster, the records and every stored document to a folder.'

    def add_arguments(self, parser):
        parser.add_argument('--out', default='export')

    def handle(self, *args, out, **options):
        root = Path(out)
        (root / 'documents').mkdir(parents=True, exist_ok=True)
        call_command('dumpdata', 'roster', database='roster', indent=2, output=str(root / 'roster.json'))
        call_command('dumpdata', 'records', database='default', indent=2, output=str(root / 'records.json'))

        store = documents()
        count = 0

        def walk(prefix: str):
            nonlocal count
            dirs, files = store.listdir(prefix)
            for f in files:
                key = f'{prefix}/{f}' if prefix else f
                target = root / 'documents' / key
                target.parent.mkdir(parents=True, exist_ok=True)
                with store.open(key, 'rb') as src, target.open('wb') as dst:
                    shutil.copyfileobj(src, dst)
                count += 1
            for d in dirs:
                walk(f'{prefix}/{d}' if prefix else d)

        walk('')
        stamp = datetime.now(timezone.utc).isoformat()
        (root / 'README.txt').write_text(f'Exported {stamp}. {count} document(s). Contains personal data: keep encrypted, delete when no longer needed.\n', encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(f'✔ Exported to ./{root} ({count} document(s))'))

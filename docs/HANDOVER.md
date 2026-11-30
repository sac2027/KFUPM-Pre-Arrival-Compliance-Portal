# Hand-over walkthrough: server, databases, settings, email, ownership

The portal is one Django application. It serves the student-facing page (the React app built by Vite into `dist/`), the
API that page talks to (`/api/...`), and a staff admin (`/admin/`). Everything runs on one Linux server that KFUPM IT
controls; there is no third-party hosting account to hand over. Budget: about an hour the first time.

## 0. What the server needs

- Linux (Ubuntu 22.04 or newer is what this was written for), **Python 3.10+**, and a web server that terminates HTTPS
  (nginx below).
- **Node.js 22.6+** only to build the front end (`npm run build`). You can build on another machine (or in CI) and copy
  `dist/` to the server instead.
- Disk for the databases and PDFs: a few hundred KB per signed declaration.

## 1. Get the code and build the front end

```bash
git clone <this repository> /srv/pacf && cd /srv/pacf
npm ci
npm run build                 # → dist/ (the student-facing page, unchanged from the Cloudflare version)
```

## 2. Python environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 3. Settings

Settings are environment variables (for a systemd service, an `EnvironmentFile`; see section 6). Locally a `.env` file
next to `manage.py` works too (`cp .env.example .env`).

| Name | Production value |
| --- | --- |
| `DJANGO_SECRET_KEY` | **required**: a long random string (`openssl rand -base64 48`) |
| `SESSION_SECRET` | a second long random string: signs the 30-minute sign-in tokens (defaults to `DJANGO_SECRET_KEY`) |
| `DJANGO_ALLOWED_HOSTS` | the site's host name(s), comma-separated, e.g. `pacf.kfupm.edu.sa` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://pacf.kfupm.edu.sa` (needed for the staff admin's login form) |
| `DJANGO_SECURE_PROXY_SSL_HEADER` | `HTTP_X_FORWARDED_PROTO` when nginx terminates HTTPS (section 6) |
| `DJANGO_HSTS_SECONDS` | `31536000` once HTTPS works |
| `CLIENT_IP_HEADER` | `HTTP_X_FORWARDED_FOR` behind nginx, `HTTP_CF_CONNECTING_IP` behind Cloudflare; empty if nothing is in front |
| `DATA_DIR` | where the databases and documents live; default `./var` |
| `EMAIL_MODE` | `smtp` (KFUPM mail relay), `resend` (Resend API) or `log` (write to the outbox table, send nothing) |
| `EMAIL_FROM` | `KFUPM Student Affairs <student-affairs@kfupm.edu.sa>` |
| `EMAIL_REPLY_TO` | the deanship mailbox |
| `EMAIL_BCC` | optional: a mailbox that receives a copy of every declaration |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | for `smtp` mode |
| `RESEND_API_KEY` | for `resend` mode |
| `DJANGO_ADMIN_URL` | optional: move the staff admin from `admin/` to a less obvious path (keep the trailing slash) |

Never set `DJANGO_DEBUG` on the live server.

## 4. Databases

There are two SQLite databases, as there were two D1 databases before: the **roster** (who may sign) and the **records**
(who signed, plus sign-in sessions, throttle counters, the email outbox, and the staff accounts). Create both:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py migrate --database roster
.venv/bin/python manage.py collectstatic --noinput     # the admin's own CSS and JavaScript
.venv/bin/python manage.py createsuperuser             # a staff login for /admin/
```

SQLite is plenty for this volume. To use PostgreSQL instead, replace the two `DATABASES` entries in `portal/settings.py`
with PostgreSQL ones (standard Django settings), `pip install psycopg`, and run the same commands.

## 5. Load the roster

```bash
.venv/bin/python manage.py import_roster data/roster.sample.csv
```

This loads the four test students below. Only these four can sign in until a real roster is imported.

| Full name | Email | Passport number |
| --- | --- | --- |
| `Eyad Salem` | `s202368990@kfupm.edu.sa` | `TEST0001` |
| `Eyad Salem` | `eyadsalem139@gmail.com` | `TEST0002` |
| `Sara Ahmed Alqahtani` | `sac@kfupm.edu.sa` | `TEST0003` |
| `Anas Ammari` | `anas.ammari@kfupm.edu.sa` | `TEST0004` |

Name, email and passport number must match. The name may be typed in any order or case (`salem eyad` works); the email and
passport number must be exact (spaces and case are forgiven). The student also picks a **nationality** from a dropdown; it
is recorded with the declaration and is never checked against the roster.

To add real students, make a CSV with the same header as `data/roster.sample.csv` and run the same command with your file.
Re-running updates students by passport number. Single students can also be added or withdrawn in the staff admin
(**Roster → Students**). `data/roster.e2e.csv` is for the automated tests only; do not import it to production.

## 6. Run it

Gunicorn runs Django; nginx terminates HTTPS in front of it. Example systemd unit, `/etc/systemd/system/pacf.service`:

```ini
[Unit]
Description=KFUPM Pre-Arrival Compliance Portal
After=network.target

[Service]
User=pacf
WorkingDirectory=/srv/pacf
EnvironmentFile=/etc/pacf.env
ExecStart=/srv/pacf/.venv/bin/gunicorn portal.wsgi --bind 127.0.0.1:8000 --workers 3
Restart=always

[Install]
WantedBy=multi-user.target
```

Example nginx site:

```nginx
server {
    listen 443 ssl;
    server_name pacf.kfupm.edu.sa;
    # ssl_certificate ... ; ssl_certificate_key ... ;
    client_max_body_size 10m;   # the signed PDF is at most 8 MB
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Django itself serves the page and its files (with the security headers and caching rules in `public/_headers`), so nginx
needs no static-file configuration. Then:

```bash
sudo systemctl enable --now pacf
curl https://pacf.kfupm.edu.sa/api/health    # → {"ok":true,"roster":true,"records":true,"documents":true}
```

**Deploying a change:** `git pull && npm ci && npm run build && .venv/bin/pip install -r requirements.txt &&
.venv/bin/python manage.py migrate && .venv/bin/python manage.py migrate --database roster &&
.venv/bin/python manage.py collectstatic --noinput && sudo systemctl restart pacf`.

## 7. Email

- **KFUPM's own mail relay (recommended):** `EMAIL_MODE=smtp` and the `EMAIL_HOST...` settings IT gives you. Mail then
  comes from a real deanship address with no outside service.
- **Resend:** `EMAIL_MODE=resend` and `RESEND_API_KEY`. Until a domain is verified in Resend, it only delivers to the
  address that owns the Resend account, and only from `onboarding@resend.dev`. To send to anyone, add the domain in Resend
  (**Domains → Add domain**); IT adds the three DNS records it shows.

The sender lives in `records/mailer.py`; another driver (for example Microsoft Graph) is one more function there.
When an email did not arrive, the record's **Email status** and **Email error** are in the staff admin.

## 8. Where to see the records

The staff admin at `https://<site>/admin/` (log in with the account from step 4):

- **Records → Submissions**: one row per signed declaration (name, email, last four of the passport, reference, time,
  email status). Read-only: a signed declaration is evidence.
- **Roster → Students**: who may sign in; searchable and editable.
- The PDFs and signatures are files under `DATA_DIR/documents/submissions/<id>/` (`declaration.pdf`, `signature.png`).
  They are never served by URL; only the student's own session can download their PDF.

From the command line: `.venv/bin/python manage.py sql "SELECT reference_number, email_status FROM submissions"`.

## 9. Backups and full export

Back up `DATA_DIR` (both `.sqlite3` files and `documents/`) with the server's normal backup. For a move or an audit:

```bash
.venv/bin/python manage.py export_data       # → ./export/roster.json, ./export/records.json, ./export/documents/…
```

Keep the export somewhere encrypted: it contains passport numbers and signatures.

## 10. Who owns it

Ownership is the server and this repository. Make sure KFUPM IT holds the server, the `/etc/pacf.env` secrets, the
backups, a superuser account in the admin, and admin rights on the Git repository (keep the repository **private**:
the KFUPM Display font licence forbids redistribution).

## 11. Local development (for whoever maintains the code)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env                 # debug on, a local secret, email in log mode
npm ci && npm run db:migrate && npm run db:seed
npm run build && npm run dev:api     # http://127.0.0.1:8788: the page, the API and the local databases
npm run dev                          # http://localhost:5173 with hot reload, the API proxied to 8788
```

In log mode nothing is emailed; every message is written to the `outbox` table of the local records database
(`npm run dev:api`, then open `/admin/` → **Outbox emails** after `manage.py createsuperuser`).

## Coming from the Cloudflare version

The API paths, request and response shapes, and the table and column names are the same as the Cloudflare Pages
Functions, D1 and R2 setup this replaced, so the browser code did not change. If real data was ever collected on
Cloudflare, export it there (`npx wrangler d1 export ...` and the R2 objects) before shutting the project down; the rows map
one-to-one onto the Django tables (timestamps were ISO strings there and are datetime columns here).

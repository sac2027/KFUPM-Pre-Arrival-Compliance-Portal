# Hand-off guide

For Student Affairs staff (wording), KFUPM IT (systems and deployment), and whoever maintains this next.
For the step-by-step server setup and hand-over, see `docs/HANDOVER.md`.

## What this is

A single-page app (Vite, React, TypeScript) served, together with its API, by a Django application. A student goes
through four steps:
**sign in** (full name, email, nationality, passport number) → **confirm five terms** → **sign** (draw, or upload an image)
→ **receipt** (reference number, and a printable signed declaration). Everything the student types stays in the
browser's memory; nothing is written to storage, URLs or logs. The two places that talk to the outside world are
deliberately small and replaceable (section 3).

## 1. For Student Affairs staff: editing the wording

All policy wording, the three external links, and the document title live in **one file**:
`src/data/compliance-terms.json`. You never need to touch the screens.

```jsonc
{
  "meta":     { "reviewStatus": { "en": "needs-review" } },  // set to "approved" once signed off
  "document": { "ref": "KFUPM-INTL-PACF", "stage": {...}, "title": {...}, "intro": {...}, "closing": {...} },
  "links": {                                  // every external URL is defined once, here
    "pdr-pdf": { "url": "https://…", "label": { "en": "…" }, "status": "unverified" }  // → "verified" when checked
  },
  "terms": [                                  // exactly five, in this order: saudi-laws, cultural-norms,
    { "id": "saudi-laws",                     //   university-policies, representation, reporting
      "title": { "en": "…" },
      "body":  { "en": [ { "text": "…" }, { "strong": "bold words" }, { "linkId": "pdr-pdf" } ] } }
  ]
}
```

- A body is a list of pieces: plain `text`, `strong` (bold) and `linkId` (a link defined under `links`). The portal is English
  only; the `{ "en": … }` shape is kept so another language can be added back later.
- After editing, run `npm run validate:terms`. It rejects a broken file with the exact path of the problem, and warns about
  anything that should be resolved before launch (unverified links, wording not yet marked `approved`, very long text).
- Never type a URL or policy sentence anywhere else: a test fails if one appears in the screens' code.
- The English intro and terms 1–2 match the legacy Google Site word for word (a test pins this). If KFUPM approves new
  wording, change the JSON **and** the matching strings in `tests/unit/terms.test.ts` in the same change.
- The Arabic version was removed at the Deanship's request; nothing in the repository depends on it.
- Changes go live when they are merged and deployed (section 4).

## 2. User-interface text (not policy)

Labels, buttons and error messages are in `src/i18n/en.json`. `{n}` style placeholders are filled in by the code.

## 3. For IT: the systems behind the form

The back end is a Django project (`manage.py`, `portal/`, `roster/`, `records/`). It replaced the earlier Cloudflare
Pages Functions, D1 and R2 with the same API, so the browser code did not change. `docs/HANDOVER.md` is the step-by-step
walkthrough for running it; this section is the map.

| Piece | Where | What it holds |
| --- | --- | --- |
| Roster | `roster/` app, database `roster`, table `students` | Who may sign in: passport number (key), name as in the passport, the student's own email, programme. Imported from CSV with `manage.py import_roster` (`npm run roster:import -- file.csv`), or edited in the staff admin. |
| Records | `records/` app, database `default`, table `submissions` | One row per signed declaration: name, **last four of the passport only**, email, nationality, the five term ids, signature and PDF keys, timestamps, email status. Also `sessions`, `verify_attempts` and the `outbox` (log-mode email). |
| Documents | `DATA_DIR/documents` (Django storage `documents`) | `submissions/<id>/declaration.pdf` and `signature.png`. Never served by URL. |
| API | `records/views.py`, `records/urls.py` | `POST /api/verify`, `POST /api/submissions`, `PUT /api/submissions/:id/document`, `POST …/resend-email`, `GET …/document.pdf`, `GET /api/health`. |
| Email | `records/mailer.py` | KFUPM's mail relay when `EMAIL_MODE=smtp`, Resend (HTTP API) when `resend`; otherwise the outbox table. Microsoft Graph would be one more driver function. |
| Page and files | `portal/views.py`, `portal/static.py` | Serves `dist/` (the Vite build) with the security headers and caching rules from `public/_headers`. |
| Staff admin | `/admin/` | Read-only submissions and outbox, editable roster. |

Rules the API enforces regardless of the browser: all four sign-in factors must match an active roster row (one generic
refusal, failures throttled per passport and per IP); a session lasts 30 minutes and records one submission; exactly the
five term ids in order; the signature must be a real PNG/JPEG ≤ 2 MB; the document a real PDF ≤ 8 MB; the email goes to
the roster address, never to one typed in the browser.

To swap the sign-in for KFUPM SSO later: keep `POST /api/verify`'s response shape (a `Session` with a Bearer token) and
replace its body; nothing in the browser changes.

## 4. Deploying

Build the page (`npm run build` → `dist/`), apply migrations, and restart Gunicorn: the exact commands are in
`docs/HANDOVER.md` §6. Settings and secrets are environment variables (§3 there). Before the first real deployment run
`npm run release:check` locally; it stays red until the wording and links in section 1 are resolved.

## 5. Tests

| Command | What it covers |
| --- | --- |
| `npm run verify` | Types, lint, ~220 browser unit tests, ~55 Django tests (`npm run test:api`: matching, throttling, tokens, validation, email, every API endpoint, the headers), terms-file schema; includes a test that builds the production bundle and proves none of the stress-test tooling ships |
| `npm run test:e2e` | ~280 real-browser tests against the local Django server and databases: English, 320 / 360 / 768 / 1280 / 1920 px, keyboard only, accessibility (axe), sign-in refusals and throttling, failure and retry of every network step, the stored and emailed PDF (byte-identical to the download), the printed PDF, the security policy |
| `npm run release:check` | Both of the above, the strict wording gate, and a production build |

Everything needs the Python environment (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`) and a
`.env` file (`cp .env.example .env`). The browser tests also need Chromium (`npx playwright install chromium`) and
`poppler-utils` (they read the generated PDF). To see the stress data, run `npm run dev` with `npm run dev:api`
in another terminal and open `/?data=worst`; `?fail=login|submit|document` makes the next such call fail once.

## 6. Brand assets and fonts

- `public/brand/`: Full Stacked lockup (unaltered), two FAST Matrix exports, and the seal. **The seal in the repo is the old
  one and must be replaced with the official Primary or Secondary seal (Brand Guidelines §4.2).** It appears only on the
  printed declaration.
- `public/fonts/`: KFUPM Display (served exactly as supplied; its licence forbids modification or reproduction, so **keep
  this repository private**) and IBM Plex Sans Arabic (open licence).
- Rules baked into tests: the lockup and Matrix are never altered, the Matrix is never mirrored, and the display
  font never renders text a student typed.

## 7. Before launch

- [ ] KFUPM reviews the English wording; set `meta.reviewStatus` to `approved`.
- [ ] Verify the three links open the right documents; set each `status` to `verified`. The docx notes the Ministry of
      Interior link as not working; the alternative URL is recorded in the `note` field.
- [ ] Replace the seal with the official artwork.
- [ ] Follow `docs/HANDOVER.md`: set up the server, the settings and secrets, create the databases, import the real roster
      (the four test students are the only ones who can sign in until then).
- [ ] Email: point `EMAIL_MODE=smtp` at KFUPM's mail relay (or verify the KFUPM domain in Resend) so messages come from
      the deanship address and reach everyone.
- [ ] Decide the open questions in `docs/qa/break-ui.md` (Back button and reload behaviour, and the others listed there).
- [ ] `npm run release:check` passes (the strict wording gate stays red until the items above are done).
- [ ] Confirm the repository is private.
- [ ] Point the domain at the server (HTTPS) and deploy.

## 8. Where things are

```
src/data/compliance-terms.json   all policy wording and links          src/features/   one folder per step
src/i18n/                        interface text (English)              src/services/   the two replaceable files
src/lib/                         validation, formatting, signatures    src/styles/     tokens, shell, forms, print
public/_headers                  security headers and caching          docs/           plan, design, audits
portal/                          Django settings, page and file serving
roster/                          who may sign: model, matching rules, CSV import
records/                         who signed: models, API views, email, export and SQL commands
```

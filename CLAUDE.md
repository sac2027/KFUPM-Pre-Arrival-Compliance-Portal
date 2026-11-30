# KFUPM Pre-Arrival Compliance Portal

English-only Vite + React + TypeScript app (Arabic was removed on request) replacing the legacy Google Sites form. Back end: a Django project (`manage.py`, `portal/`, `roster/`, `records/`) that serves the built app from `dist/`, the `/api/*` endpoints, two databases (roster, records), the documents store and a staff admin (see docs/HANDOVER.md). It replaced Cloudflare Pages Functions/D1/R2 with the same API contract. Plan: `docs/superpowers/plans/2026-11-01-kfupm-pre-arrival-portal.md` (its **Global Constraints** apply to every task). Design: `docs/superpowers/specs/2026-11-01-kfupm-portal-design.md`.

## Commands
`npm run verify` (typecheck + lint + unit tests + Django tests + terms validation) must be green before every commit. `npm run test:e2e` runs Playwright against Django. Python runs from `.venv` via `node scripts/py.mjs` (set up: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && cp .env.example .env`). One atomic commit per plan task.

## Hard rules
- All policy text and external URLs live only in `src/data/compliance-terms.json`. No policy string or URL in `.tsx`.
- UI talks to I/O only through `src/services/authService.ts` and `dbService.ts` (the IT hand-off seams). Keep the API in `records/views.py` compatible with them; change the Django side, not the front end.
- Security headers and caching for the page live only in `public/_headers` (Django applies them).
- CSS logical properties only; no `left`/`right` in component CSS. Animate `transform`/`opacity` only; honour `prefers-reduced-motion`.
- PII (passport, email, name, signature) is memory-only: never in URLs, storage, or `console.*`.
- Brand (see plan Global Constraints): Full Stacked lockup and generator-exported FAST Matrix SVG unaltered; Seal only on the print view. Headlines = KFUPM Display, body and all typed text = IBM Plex Sans Arabic, fallback Segoe UI/system-ui. KFUPM Display is served as supplied (licence) and never renders user-entered text (ASCII-only). Green `#009767` is never body text. WCAG 4.5:1 wins over the brand chart where they differ.

## Skills by phase (load when the phase starts; they persist for the session, re-load after a context reset)
- Planning / architecture: writing-plans, brainstorming, graphify (after the scaffold exists)
- Visual design (Tasks 6-9): frontend-design, design-taste-frontend, impeccable
- Motion and micro-interactions (Tasks 8-10, 12): emil-design-eng, animate
- Stress and audit (Tasks 12-13): break-ui, web-design-guidelines
- Tests (Task 14): playwright-skill

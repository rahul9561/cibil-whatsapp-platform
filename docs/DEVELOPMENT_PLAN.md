# Development Plan

Companion to [ARCHITECTURE.md](ARCHITECTURE.md). Work proceeds one phase at a time; each phase ends
with tests passing and a short change summary before the next phase starts. Existing files are
inspected before any change, and nothing is overwritten without confirmation.

## Phase 0 — Inspection & architecture ✅ (this phase)
- Inspected folder: empty `backend/ frontend/ infrastructure/ docs/ tests/`, empty `README.md.txt`,
  `.env.example` exists as a **directory**; no git repo.
- Tooling found: Python 3.11.1, Node 24.12, Docker 29.7, Git 2.51.
- Deliverables: `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT_PLAN.md`.

## Phase 1 — Project scaffolding ✅
- `git init`, `.gitignore`, `.editorconfig`, pre-commit (ruff lint + format; Prettier/ESLint arrive with the frontend in Phase 9).
- Custom `accounts.User` (UUID pk, email login) created before the first migration; roles/2FA in Phase 2.
- Replace `.env.example` directory with a file; rename `README.md.txt` → `README.md` (with confirmation).
- Django project `backend/config` with split settings (base/dev/test/prod), env via `django-environ`.
- Docker Compose **dev** stack: MySQL 8, Redis, web, worker, beat.
- Celery app wiring, health endpoints, structured logging with PII filter.
- **Exit:** `docker compose up` boots; `pytest` runs a smoke test; `/healthz` returns 200.

## Phase 2 — Core: security primitives, users, audit ✅
- `core`: `EncryptedTextField` (MultiFernet), blind-index helper, key-rotation command, base model (UUID, timestamps),
  startup checks on keys, shared redaction rules.
- `accounts`: roles + capability matrix, permission classes, TOTP 2FA, session auth API
  (`/api/v1/auth/{csrf,login,logout,me,2fa/setup,2fa/confirm,2fa/verify}`), per-IP throttle + per-account lockout.
- `audit`: append-only `AuditLog` with hash chain, `verify_audit_chain` command, request-id middleware.
- **Exit:** tests for encryption round-trip/rotation, blind index lookup, audit immutability, role checks.

## Phase 3 — Domain models & migrations ✅
- `customers`, `reports`, `payments`, `followups`, `messaging`, `conversations`, `WebhookEvent`.
- Status enums kept separate; `active_lock` unique constraint; all unique external IDs.
- Django admin (read-only, 2FA-protected, PII masked) for debugging.
- Shared factory_boy factories in `apps/core/testing/factories.py`.
- **Exit:** migrations apply on MySQL; model tests for constraints (duplicate active request rejected, etc.).

## Phase 4 — Service layer & adapters (mocks) ✅
- Adapter interfaces + `Mock*` implementations for provider, WhatsApp, Razorpay.
- Services: `ReportService` (initiate OTP, verify, fetch, store PDF), `PaymentService`,
  `FollowUpService`, `MessagingService` (24-h window logic), `ReportStorage` (encrypted private files).
- Celery tasks with typed retries and queues.
- **Exit:** full happy path + failure paths run end-to-end against mocks in tests.
- Done: adapters in `reports/providers`, `messaging/gateway`, `payments/gateway` (mock scenarios are
  documented in each `mock.py`); services in each app's `services.py`; tasks in `reports/tasks.py` and
  `payments/tasks.py`, routed by `CELERY_TASK_ROUTES`. Verified end to end through the live worker in Docker.

## Phase 5 — Backend REST APIs ✅
- DRF viewsets per §8 of the architecture, filters, pagination, OpenAPI schema.
- Object-level permissions, PII masking/reveal, audited PDF download.
- **Exit:** API tests for every endpoint × role matrix; OpenAPI schema generated.
- Done: 49 operations under `/api/v1/` (`config/api_urls.py`); schema at `/api/v1/schema`, Swagger UI at
  `/api/v1/docs` (staff only), exported to `docs/openapi.yaml`. Settings are read-only for now; editing them
  at runtime needs a DB-backed settings model (to schedule with the dashboard work).

## Phase 6 — Razorpay integration ✅ (code; live test-mode check pending keys)
- Real `RazorpayGateway` using official SDK (test mode), payment-link creation/resend/cancel.
- Webhook endpoint: raw-body signature check, `WebhookEvent` dedupe, async processing,
  amount/currency verification, reconciliation job, refunds (request → approve → process).
- **Needs:** Razorpay test keys + webhook secret.
- **Exit:** idempotency/replay/concurrency tests; manual test with Razorpay test mode.
- Done: `RazorpayGateway` (official SDK, explicit timeouts), `POST /webhooks/razorpay`, event processing,
  retry-safe refunds, reconciliation (every 10 min) and failed-webhook retry (every 5 min) in Celery beat.
- **Still to do with real test keys:** set `PAYMENT_GATEWAY=razorpay` + the three `RAZORPAY_*` variables,
  register the webhook URL in the Razorpay dashboard (events: `payment_link.paid`, `payment_link.expired`,
  `payment_link.cancelled`, `refund.processed`, `refund.failed`) and run one real test-mode payment and
  refund. Confirm the duplicate-`reference_id` error text and the payment-link list filter against the
  current Razorpay docs at the same time.

## Phase 7 — WhatsApp integration & conversation bot ✅ (code; live number test pending)
- Real `CloudApiWhatsAppGateway`: text, interactive buttons, templates, media upload, documents.
- Webhook: verify-token handshake, `X-Hub-Signature-256` check, dedupe, status updates → `MessageLog`.
- Conversation state machine, validation, global commands, OTP redaction path.
- **Needs:** WABA, phone number ID, access token, app secret, approved templates.
- **Exit:** state-machine unit tests; OTP-never-persisted tests; manual test on a test number.
- Done: `CloudApiWhatsAppGateway`, `GET/POST /webhooks/whatsapp`, bot (`apps/conversations/bot.py`),
  customer copy in `apps/conversations/copy.py` (consent text is a draft for legal review), outcome
  notifications, and `manage.py whatsapp_simulate` for chatting with the bot locally.
- **Still to do with Meta credentials:** create the WhatsApp app and test number, set the five `WHATSAPP_*`
  variables, register `https://<domain>/webhooks/whatsapp` (field `messages`), submit the four templates
  (`payment_link_v1`, `payment_reminder_v1`, `report_delivery_v1` with a document header, `report_expired_v1`)
  with `backend/scripts/submit_whatsapp_templates.py --submit`, and run one real conversation. Re-check the
  Graph API version and error codes at the same time.
- Templates are defined once in `apps/messaging/templates.py` (wording, examples, parameter count); settings,
  the parameter check in `MessagingService` and the submission script all read it.

## Phase 8 — Celery reminders, escalation & scheduled jobs ✅
- Beat schedule per §11; reminder dispatch with `skip_locked`; escalation; auto-close on payment;
  stale-request expiry; PDF purge; daily aggregates.
- **Exit:** tests with `freezegun` for cadence, no double send, stop conditions.
- Done: `apps/followups/tasks.py` (dispatch, send, escalate) and `apps/reports/maintenance.py` (expiry,
  stuck-fetch restart, PDF purge); schedule in `CELERY_BEAT_SCHEDULE` (IST).
- Deliberately not built: `build_daily_aggregates`. Dashboard and revenue queries run live and are fast at the
  expected volume; add aggregate tables only if those endpoints become slow.
- Not built yet: in-app/e-mail notification to assignees on escalation (escalations show on the dashboard and
  in the follow-up queue with priority HIGH).

## Phase 9 — React admin dashboard ✅
- Vite + Tailwind scaffold, auth/2FA, layout, role-aware navigation.
- Pages in order: Follow-ups queue (highest business value) → Report requests → Payments/Refunds →
  Customers → Messages → Dashboard/Analytics → Staff → Audit → Settings.
- **Exit:** Vitest/RTL tests for key flows; production build served by Nginx locally.
- Done: Vite + React 18 + React Router + TanStack Query + Tailwind + Recharts; every page listed above; role-aware
  navigation; 2FA enrolment with QR code. Served by nginx at http://localhost:8080 in the dev stack
  (`infrastructure/nginx/dev.conf`). `seed_dev_staff` creates local accounts and demo data.
- Deviations: plain controlled forms instead of React Hook Form + Zod (forms are small); JavaScript rather
  than TypeScript; Prettier for formatting (no ESLint yet). Backend addition: `GET follow-ups/assignees`
  so admins can assign without the staff-management capability.

## Phase 10 — Real provider adapter ✅ Surepass (code; live call pending a token)
- Provider: Surepass `credit-report-cibil/fetch-report-pdf`, built from the request/response sample supplied
  on 2026-11-24 (`apps/reports/providers/surepass.py`). Set `CREDIT_PROVIDER=surepass` + `SUREPASS_API_TOKEN`.
- This endpoint has **no OTP**: providers now declare `requires_otp` and `required_fields`; the bot asks
  name, PAN and gender (no date of birth) and fetches right after consent. A PAN-misuse guard
  (`PAN_GUARD_DAYS`) blocks the same PAN on another number and several PANs on one number.
- The PDF link expires in 10 minutes: it is downloaded immediately (https, allowed hosts, size cap, must be a
  PDF) and saved encrypted in private storage; a retry re-downloads instead of paying for a second pull.
- Prefill-by-mobile (sample supplied 2026-11-24): the customer only sends "Hi". After consent, name/PAN/gender
  are looked up for their own WhatsApp number (`prefill_by_mobile`), held encrypted in Redis (not the
  database) and shown masked for "Is this you?". "No, not me" discards them and the customer types details;
  no record / several PANs / provider down also fall back to typing. Everything else in the prefill response
  (addresses, e-mail, other IDs) is discarded. `PREFILL_BY_MOBILE`, `PREFILL_MAX_PER_DAY`.
- Alternate mobile number: if nothing is found for the WhatsApp number, or the customer taps "No, not me",
  the bot shows "Use another number" (up to 2 per request, each counting toward `PREFILL_MAX_PER_DAY`). Nothing
  from that lookup is shown until the customer types the code sent to that number on WhatsApp (10 minutes, 3
  attempts, capped sends; `ALT_MOBILE_VERIFY=pan` asks for the matching PAN instead), so a number can't be used to find out whose it is. The proven number is stored
  encrypted on the request (`ReportRequest.applicant_mobile`) and sent to the bureau instead of the WhatsApp
  number. "Type my details" is always offered.
- Payment before report (`PAYMENT_BEFORE_REPORT=true`, default): after consent and confirmed details the
  request waits in `awaiting_payment`; the bureau is only asked once Razorpay confirms the payment. If no
  report can be provided, a refund request is opened for staff to approve. Providers with their own OTP
  keep report first, payment after.
- To confirm with Surepass: the prefill "not found" response;  sandbox URL; accepted gender values; the response for "no credit history";
  whether timed-out calls are billed and can be looked up; whether an OTP/consent-verified variant exists.
- SmartAuth "bureau B" (client code supplied 2026-11-25) is now the main provider: `CREDIT_PROVIDER=smartauth`,
  `apps/reports/providers/smartauth.py`. `POST {BUREAU_B_BASE_URL}/TILJ` with an `authkey` header and name,
  mobile, PAN; it asks only name and PAN (no gender). The PDF is generated on our server from `cibilData`
  with the business's own `befisc_reportforge` package (GitHub, pinned commit), so storage, delivery and the
  `report_delivery_v1` template are unchanged and no link from the response is ever downloaded.
  Prefill-by-mobile (and the alternate-number option) keeps using Surepass when a Surepass token is set.
  Surepass stays selectable (`CREDIT_PROVIDER=surepass`).
- Implement the authorised partner's adapter strictly from its documentation; contract tests against its sandbox.
- Can run in parallel with Phases 8–9 once documentation arrives.

## Phase 11 — Production deployment ✅ (staging deploy pending a VPS)
- Prod Dockerfiles (multi-stage, non-root), `docker-compose.prod.yml`, Nginx + TLS, UFW,
  backups, log rotation, Sentry, runbook (`docs/RUNBOOK.md`), deployment checklist.
- Security review: headers, secrets, dependency audit (`pip-audit`, `npm audit`), OWASP checks.
- **Exit:** staging deploy on the VPS with test-mode keys; go-live checklist signed off.
- Done: production images (non-root, static files baked in, tests run during the frontend build),
  `docker-compose.prod.yml`, nginx with TLS, HSTS, CSP and rate limits, privacy-safe access logs (no query
  strings), optional Sentry with PII stripping, Let's Encrypt bootstrap, encrypted + verified backups and a
  restore script, `docs/RUNBOOK.md`, `docs/GO_LIVE_CHECKLIST.md`. Dependency audits clean (pip-audit, npm audit);
  React Router 6 -> 7 and Vite 6 -> 8 / Vitest 2 -> 5 to clear advisories.
- Verified locally with `docker-compose.prod.local.yml` (self-signed cert): HTTPS redirect and headers, rate
  limiting, readiness hidden, non-root Gunicorn, `check --deploy`, worker/beat, backup -> restore round trip.
- Found and fixed while checking: PII in access logs (nginx default log, Django request repr), customer search
  terms in the browser URL, eager loading of the chart bundle, bot starting a new paid request on "thank you".

## Definition of done (every phase)
1. Code + migrations reviewed against the architecture doc (doc updated if the design changed).
2. `pytest` (and frontend tests where relevant) passing; lint clean.
3. Change summary: files added/changed, decisions, anything deferred.

## CRIF High Mark next to CIBIL (2026-11-30)
- When `CRIF_PROVIDER` is set the bot first asks *CIBIL or CRIF*; each choice is its own paid request
  (`ReportRequest.report_type`, price `CRIF_REPORT_PRICE_PAISE` or the CIBIL price). Without it nothing changes.
- CRIF via IDSPay (`apps/reports/providers/idspay_crif.py`), built from the client and response supplied by
  the business: `POST {IDSPAY_BASE_URL}/crif/Credit-ScoreV4` with name + mobile (no PAN). The PDF is made on
  our server by the business's `crif-pdf-engine` (GitHub, pinned commit). Prefill (Surepass) fills the name.
- To confirm with IDSPay: how a "no record" response looks, single-word names, billing of timed-out calls.

## CIBIL via IDSPay TransUnion Hybrid (2026-11-30)
- Replaces SmartAuth as the CIBIL provider: `CREDIT_PROVIDER=idspay`
  (`apps/reports/providers/idspay_cibil.py`), built from the client code and response sample supplied by the
  business. `POST {IDSPAY_BASE_URL}/srv5/transunion-Score-Hybrid` with the IDSPAY_* credentials, forename,
  surname, 10-digit phone, gender (Male/Female), PAN, date of birth and `generate_xaler_reports=Y`; email when
  known. No OTP, so the PAN-misuse guards apply. Prefill (Surepass) fills name/PAN/gender; the bot asks the
  date of birth.
- The PDF is generated on our server from the response by the business's `cibil-pdf-engine`
  (github.com/rahul9561/normal-cibil-report, pinned commit; WeasyPrint, so the backend image now installs
  Pango/HarfBuzz and DejaVu fonts). The response's `pdf_url` is never downloaded. Score =
  `data.report_summary.credit_score`, reference = `control_number`.
- `IV_IN_PROGRESS` (bureau wants extra identity verification) and `data.status=pending` fail the request with
  `cibil_iv_pending`; the customer is told they weren't charged. SmartAuth stays selectable
  (`CREDIT_PROVIDER=smartauth`) as a fallback.
- To confirm with IDSPay: how to continue an `IV_IN_PROGRESS` request (alternate mobile), the "no record"
  response, how middle names should be sent, billing of timed-out calls.

**PAN card photo/PDF (2026-12-04):** while name, PAN or date of birth is asked, the customer may send the card
instead (`PAN_CARD_UPLOAD`, default on; `apps/conversations/pan_card.py`). It is read on our server with
Tesseract/pdfium and never sent elsewhere. The confirmation then shows PAN and date of birth in full,
because OCR can misread a character. Password-protected e-PAN PDFs are refused with a request for a photo.

**PAN card kept for staff (2026-12-05):** the file the customer sends is now kept, AES-256-GCM encrypted in
private storage like report PDFs (`apps/customers/documents.py`, model `CustomerDocument`), also when it couldn't
be read. Super Admin/Admin open it from the customer page (Documents card); every opening is audited
(`customer.document_viewed`), listing is not. Only JPEG/PNG/WebP/PDF (checked by content) are kept and served
`inline` with `nosniff`. Deleted after `PAN_CARD_KEEP_DAYS` (default 30, beat task at 02:40) and at once on RESET.
The bot's hint now tells the customer this (all five languages). Needs legal review with the consent text.

# Progress

## Phase 0 — skeleton and infrastructure ✅
**Done:** settings split, env-based config, `.env.example`, Docker image and Compose stack
(web, db, redis, kafka, worker, beat, nginx), JSON logging with request ids, error envelope,
`/health/` and `/health/live/`, CI workflow. 4 tests pass; full stack verified healthy via Nginx.

**Pending:** all domain modules.

**Decisions**
- Custom `User` created now; Django needs it before the first migration.
- `django-fsm-2` (maintained drop-in fork, same `django_fsm` import) instead of the archived `django-fsm`.
- Postgres is not published to the host, so it cannot clash with a local server on 5432.
- Tests run inside the `test` Compose service, against real Postgres.

## Phase 1 — accounts, products, quotes ✅
**Done:** roles, KYC with masked PAN, JWT register/login/refresh/logout with blacklist, versioned rate
tables, pure premium engine for motor and health, quotes with guardian object permissions, audit history
on users. 48 tests pass.

**Decisions**
- Rating data is rows in `RateRule`; publishing creates a new table version, and each quote records which one priced it.
- The full Aadhaar number is never stored.
- Rates in the catalogue are illustrative, not any insurer's tariff.
- GST is a rate rule (motor 18%, individual health 0%), so a tax change needs no deploy.

## Phase 2 — policies, payments, documents, notifications ✅
**Done:** proposal with underwriting referral, gateway port (Razorpay adapter and mock), signed idempotent
webhook, refunds, reconciliation, issuance with gapless policy numbers and versions, premium ledger,
WeasyPrint schedule, email plus mocked SMS/WhatsApp. 61 tests pass; stack re-verified.

**Mocked**
- Razorpay: the in-process `MockGateway` is used when no keys are set (`PAYMENTS_ALLOW_MOCK`). The real
  adapter is tested against a stubbed HTTP layer only; it has not been run against the Razorpay sandbox.
- SMS and WhatsApp providers only log.

**Decisions**
- Fulfilment is a registry, so `payments` never imports domain apps.
- Money that cannot be fulfilled (for example a declined proposal) is refunded automatically.
- PDF rendering refuses every external fetch.

## Phase 3 — claims ✅
**Done:** `django-fsm` state machine (protected status), FNOL to closure, document upload with size,
extension and magic-byte checks, authenticated downloads, surveyor assignment with per-object access,
policy-then-claim row locks, authority limits, SLA timers, timeline and field-level audit history.
75 tests pass, including two multi-threaded Postgres race tests.

**Decisions**
- Payable = assessed, less parts depreciation (without zero-dep) and compulsory deductible, capped at the
  sum insured remaining after other approved claims.
- The cover in force on the incident date (policy version) decides add-ons and sum insured.
- Uploads are never served by Nginx.

**Not modelled:** third-party liability claims, cashless hospital flow, virus scanning of uploads.

## Phase 4 — endorsements, renewals, commissions ✅
**Done:** mid-term changes with pro-rata premium, underwriter approval, additional-premium payment or
automatic refund; renewal reminders at 30/15/7 days, NCB carry-forward, expiry and lapse; commission
accrual with clawback, monthly statements with TDS. 99 tests pass; stack re-verified.

**Decisions**
- Endorsements re-rate with the inception rate table and rating date, so only the change moves the price.
- Commission excludes the third-party portion and accrues from the premium ledger (one entry per ledger row).
- Reminders pick the tightest due bucket, so a missed Beat run catches up without duplicates.

**Limitation:** once a renewal is issued the expiring policy is marked RENEWED and can no longer be endorsed.

## Phase 5 — fraud, events, reports ✅
**Done:** four red-flag rules with review workflow (open high-severity flags block approval), transactional
outbox with Kafka relay, GWP / loss ratio / claims TAT / renewal ratio reports, N+1 guard tests, seed
command. 118 tests pass. End-to-end smoke on the real stack: seed, login, reports, PDF download,
events visible in Kafka topics, notifications sent by the worker.

**Changed during this phase:** two Phase 3 tests filed two same-day claims on one policy, which the new
duplicate rule correctly holds. The tests now use different incident dates.

## Phase 6 — hardening ✅
**Done:** project deploy checks, Nginx admin-login rate limit, production Compose override (boots healthy,
redirects to HTTPS), Sentry wiring, Locust test with measured results, clean OpenAPI validation,
deployment guide, security checklist, final README. 126 tests, 96% coverage.

**Fixed in this phase:** the vehicle-overlap check ran only at proposal time, so two paid proposals could
double-insure a vehicle or strand a captured payment. It now runs again at issuance and refunds; two
regression tests were written first and seen to fail.

**Not verified:** real Razorpay sandbox, real Sentry DSN, CI on GitHub, AWS/Render deployment.
`requirements.lock` records the versions tested locally.

## Phase 7 — web interface ✅
**Done:** `apps/web` with Django templates and HTMX (landing, sign-up, quote with live price, proposal
and demo payment, policies, claims, approvals, payments, business dashboard). 136 tests, 96% coverage.

**Not verified:** HTMX interactions in a real browser (tested through the Django test client; layout
checked with static screenshots). **Not included:** Razorpay checkout screen, endorsements other than add-ons.

## Phase 8 — web UI/UX redesign
**Done:** shared design system (tokens, components, inline SVG icons), mobile layout and menu, grouped
forms with browser hints, live-price loading state, claim progress stepper, empty states, error toast
for failed HTMX requests, keyboard and screen-reader basics. Checked in Edge: live price, policy
search, password toggle, mobile menu.

**Not checked in a browser:** approve/reject, document verify and claim actions (server tests only).
No formal accessibility audit.

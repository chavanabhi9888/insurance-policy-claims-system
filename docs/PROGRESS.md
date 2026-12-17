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

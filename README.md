# Insurance Policy & Claims Management System

A Django REST backend for motor and health insurance: quote → proposal → payment → policy → endorsement →
renewal, with a claims workflow, agent commissions, fraud flags, domain events and management reports.

All rates, names and data are fictional. This is a portfolio project, not a product for real insurance.

**Stack:** Python 3.12 · Django 5.2 · DRF · PostgreSQL 16 · Redis · Celery + Beat · Kafka ·
django-fsm-2 · django-guardian · django-simple-history · drf-spectacular · SimpleJWT · WeasyPrint ·
Razorpay (adapter + mock) · Docker Compose · Gunicorn · Nginx · GitHub Actions · pytest

## Quick start

Needs Docker only.

```bash
docker compose up -d --build
docker compose exec web python manage.py seed_data
```

| URL | What |
|---|---|
| http://localhost:8080/api/docs/ | Swagger UI |
| http://localhost:8080/health/ | database, Redis and Kafka status |
| http://localhost:8080/admin/ | Django admin (`admin@example.test`) |

Demo users share the password `Demo-Passw0rd!2026` (override with `seed_data --password`):
`admin@`, `underwriter@`, `officer@`, `surveyor@`, `agent@`, and customers such as `aarav@` and `diya@`,
all at `example.test`.

## Web interface

Open http://localhost:8080/ after seeding. It is server-rendered Django templates with HTMX
(vendored, so no CDN), using the same services and permission rules as the API. "Harbourleaf
Insurance" is a fictional brand.

| Sign in as | You can |
|---|---|
| `aarav@example.test` (customer) | price and buy a policy, download the PDF, renew, add or remove an add-on, file and track a claim |
| `officer@`, `surveyor@`, `underwriter@` | work claims and approvals for their role |
| `admin@example.test` | business dashboard: premium, loss ratio, claims, fraud flags, renewals, top agents |

All demo accounts use the password `Demo-Passw0rd!2026`.

Limits: web payment works only with the mock gateway (no Razorpay checkout screen), and add-on
changes are the only mid-term change in the UI; other endorsements go through the API.

## Try the main flow

```bash
BASE=http://localhost:8080/api/v1
TOKEN=$(curl -s $BASE/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"aarav@example.test","password":"Demo-Passw0rd!2026"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access"])')

# 1. quote
curl -s $BASE/quotes -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{
  "product": "private-car",
  "motor": {"registration_number": "MH14XY4321", "make_model": "Sample Hatch",
            "ex_showroom_price": "800000", "engine_cc": 1197, "registration_date": "2024-01-15",
            "city": "Pune", "ncb_years": 1, "addons": ["ZERO_DEP", "RSA"]}}'
# 2. POST $BASE/proposals          {"quote_id": .., "start_date": "<today>", "nominee_name": "..", "nominee_relation": ".."}
# 3. POST $BASE/proposals/{id}/pay
# 4. POST $BASE/payments/{id}/simulate-capture     (mock gateway only)
# 5. GET  $BASE/policies/{id}/document             (PDF)
```

## Architecture

```mermaid
flowchart LR
  C[Client] --> N[Nginx] --> W[Gunicorn / Django + DRF]
  W --> PG[(PostgreSQL)]
  W --> R[(Redis)]
  R --> CW[Celery worker]
  CB[Celery Beat] --> R
  CW --> PG
  CW -->|outbox relay| K[(Kafka)]
  CW --> M[Email / mock SMS / mock WhatsApp]
  W <-->|orders, signed webhooks| RZ[Razorpay or mock]
```

```
config/            settings (base, dev, test, prod), urls, celery
apps/<domain>/     models · services (writes) · selectors (reads) · serializers · views (thin)
apps/quotes/engine pure premium calculation, no Django imports
tests/  docker/  loadtest/  docs/
```

Full ER diagram, claim state machine and endpoint list: [docs/PLAN.md](docs/PLAN.md).

### Claim state machine

```mermaid
stateDiagram-v2
  [*] --> FNOL
  FNOL --> DOCUMENTS_PENDING
  DOCUMENTS_PENDING --> SURVEY
  SURVEY --> ASSESSMENT
  ASSESSMENT --> APPROVED
  APPROVED --> SETTLED
  SETTLED --> CLOSED
  FNOL --> REJECTED
  DOCUMENTS_PENDING --> REJECTED
  SURVEY --> REJECTED
  ASSESSMENT --> REJECTED
  REJECTED --> CLOSED
  FNOL --> CLOSED: withdrawn
  DOCUMENTS_PENDING --> CLOSED: withdrawn
```

## API

Interactive docs at `/api/docs/`, schema at `/api/schema/`. All paths are under `/api/v1/`.

- **Auth:** `Authorization: Bearer <access token>`; refresh tokens rotate and are blacklisted on logout.
- **Pagination:** `?page=` and `?page_size=` (max 100). Filtering and `?ordering=` on list endpoints.
- **Errors:** always the same shape, and every response carries `X-Request-ID`.

```json
{"error": {"code": "exceeds_payable", "message": "Amount exceeds what is payable.",
           "details": {"max_payable": "49000.00"}, "request_id": "3f0c..."}}
```

- **Access:** a record you may not see returns 404; an action your role may not perform returns 403.

## Tests and quality

```bash
docker compose run --rm test pytest --cov       # real PostgreSQL; fails under 80% coverage
docker compose run --rm test ruff check .
```

Last local run: **141 tests passed, 96% line and branch coverage.** The suite includes hand-computed premium
cases, webhook idempotency, multi-threaded approval races, N+1 query guards and object-permission checks.

`manage.py check --deploy` under production settings reports no security warnings.

**Load test** (`loadtest/locustfile.py`, 20 users for 60 s on a 4 vCPU / 4 GB Docker VM, 3 Gunicorn workers
× 2 threads): 548 requests, 0 failures, 9.6 req/s, median 150 ms, p95 3.9 s. The tail is poor: all users log
in at once and password hashing is CPU bound (login median about 10 s). This is a smoke-level load test, not
a capacity figure.

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Services and selectors; thin views | Rules are testable without HTTP and reusable from tasks and commands | More files |
| Premium engine is pure functions over a `RateBook` | Deterministic unit tests; no database | A loader step between ORM and engine |
| Rates are versioned rows; quotes keep their table | A rate change cannot reprice an existing policy; endorsements re-rate consistently | Publishing means a whole new table |
| Money is `Decimal`, rounded half-up in one module; JSON stores strings | No float drift | Explicit conversions |
| Policy versions are immutable snapshots | A claim uses the cover in force on the incident date | Some duplication |
| Lock order: policy, then claim | Two claims cannot together exceed the sum insured; no deadlocks | Approvals on one policy are serialised |
| Protected FSM field | Status changes only through named transitions | Admin cannot "just fix" a status |
| One `apply_capture` for webhook, reconciliation and simulation | Idempotent in one place; event row and effects commit together | |
| Money that cannot be fulfilled is refunded | Stale or duplicate payments never strand funds | Needs refund monitoring |
| Overlap is re-checked at issuance, under the number counter's lock | Two paid proposals cannot double-insure a vehicle | Motor issuance is serialised |
| Transactional outbox | No lost or phantom events | At-least-once: consumers dedupe on `event_id` |
| guardian for customer, agent, surveyor; role-wide for back office | Per-object rules where they matter | Generic permission tables need attention at scale |
| Gateway, publisher and providers behind small interfaces | Runs and tests with no external accounts | Real adapters are less exercised |

## Domain events

Topics `insurance.quote_created`, `insurance.policy_issued`, `insurance.endorsement_done`,
`insurance.claim_registered`, `insurance.claim_settled`, keyed by business number. No personal data.

```bash
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 --include 'insurance.*' --from-beginning
```

## Scheduled jobs

| Job | When (IST) |
|---|---|
| Outbox relay | every 10 s |
| Payment reconciliation, claim SLA check | every 15 min |
| Policy expiry and lapse | daily 00:15 |
| Renewal reminders (30/15/7 days) | daily 09:00 |
| Commission statements | 1st of the month 02:00 |

## Known gaps

- Razorpay has not been run against the real sandbox; the adapter is tested with stubbed HTTP.
- SMS and WhatsApp are mocks. The CI workflow has not yet run on GitHub.
- No policy cancellation flow, third-party liability claims or cashless hospitalisation.
- After a renewal is issued, the expiring policy can no longer be endorsed.
- Gateway calls happen inside database transactions, holding row locks during network I/O.
- Uploads and PDFs live on a local volume (no object storage) and are not virus scanned.
- PAN is stored unencrypted, including in audit history.
- Registration reveals whether an email is taken; there is no MFA.
- An agent can quote for any customer whose email they know; there is no consent step.
- Kafka is configured without SASL/TLS and no consumer ships with the project.

## More

[Deployment](docs/DEPLOYMENT.md) · [Security checklist](docs/SECURITY.md) · [Build log](docs/PROGRESS.md)

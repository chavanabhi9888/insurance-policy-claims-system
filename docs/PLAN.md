# Build Plan — Insurance Policy & Claims Management System (motor + health)

## 1. Architecture

```mermaid
flowchart LR
  C[Client] --> N[Nginx] --> W[Gunicorn / Django + DRF]
  W --> PG[(PostgreSQL)]
  W --> R[(Redis: cache, broker, throttles)]
  R --> CW[Celery worker]
  CB[Celery Beat] --> R
  CW --> PG
  CW -->|outbox relay| K[(Kafka)]
  CW --> M[Email / mock SMS / mock WhatsApp]
  W <-->|orders, webhooks| RZ[Razorpay sandbox or mock]
```

Layering inside every app:

| Layer | Responsibility |
|---|---|
| `views.py` | authn/authz, call a service or selector, serialize. No business rules. |
| `serializers.py` | input shape validation and output representation |
| `services.py` | writes, transactions, locks, domain rules |
| `selectors.py` | reads, visibility filtering, query optimisation |
| `models.py` | schema, constraints, indexes |

Pure logic (premium, pro-rata, NCB, fraud predicates) takes plain values and never touches the ORM.

## 2. Folder structure

```
config/settings/{base,dev,prod,test}.py   config/{urls,celery,wsgi,asgi}.py
apps/common         errors, pagination, request-id, logging, health, money, sequences, seed
apps/accounts       custom user, roles, KYC, JWT
apps/products       products, add-ons, rate tables
apps/quotes         premium engine (engine/), quotes
apps/policies       proposals, policies, versions, premium ledger, PDF
apps/payments       gateway interface, orders, webhooks, refunds, reconciliation
apps/notifications  email + mock SMS/WhatsApp
apps/claims         FSM, documents, survey, SLA
apps/endorsements   mid-term changes, pro-rata
apps/renewals       reminders, renewal quotes, lapse
apps/commissions    rules, accrual, statements
apps/fraud          rule engine and flags
apps/events         outbox, publisher, relay, consumer
apps/reports        read-only dashboards
tests/              factories, unit and API tests per module
docker/             nginx, entrypoint
docs/  loadtest/  .github/workflows/
```

## 3. ER diagram

```mermaid
erDiagram
  USER ||--o{ QUOTE : "requests / sells"
  PRODUCT ||--o{ ADDON : offers
  PRODUCT ||--o{ RATE_TABLE : "priced by"
  RATE_TABLE ||--|{ RATE_RULE : contains
  PRODUCT ||--o{ QUOTE : for
  QUOTE ||--o| PROPOSAL : becomes
  PROPOSAL ||--o| POLICY : issues
  POLICY ||--|{ POLICY_VERSION : versions
  POLICY ||--o{ PREMIUM_LEDGER : books
  POLICY |o--o| POLICY : renews
  PROPOSAL ||--o{ PAYMENT : "paid by"
  ENDORSEMENT ||--o{ PAYMENT : "paid by"
  PAYMENT ||--o{ REFUND : refunded
  POLICY ||--o{ ENDORSEMENT : changed_by
  POLICY ||--o{ RENEWAL_NOTICE : reminded
  POLICY ||--o{ CLAIM : "claimed on"
  CLAIM ||--o{ CLAIM_DOCUMENT : has
  CLAIM ||--o| SURVEY_REPORT : has
  CLAIM ||--o{ CLAIM_EVENT : timeline
  CLAIM ||--o{ FRAUD_FLAG : flagged
  USER ||--o{ COMMISSION_ENTRY : earns
  POLICY ||--o{ COMMISSION_ENTRY : generates
  PAYOUT_STATEMENT ||--o{ COMMISSION_ENTRY : groups
  USER ||--o{ NOTIFICATION : receives
  OUTBOX_EVENT {
    uuid id
    string event_type
    json payload
    datetime published_at
  }
```

## 4. Claim state machine

```mermaid
stateDiagram-v2
  [*] --> FNOL: register
  FNOL --> DOCUMENTS_PENDING: request documents
  DOCUMENTS_PENDING --> SURVEY: documents complete + surveyor assigned
  SURVEY --> ASSESSMENT: surveyor submits report
  ASSESSMENT --> APPROVED: officer approves (row locks)
  FNOL --> REJECTED
  DOCUMENTS_PENDING --> REJECTED
  SURVEY --> REJECTED
  ASSESSMENT --> REJECTED
  APPROVED --> SETTLED: payout recorded
  SETTLED --> CLOSED
  REJECTED --> CLOSED
  FNOL --> CLOSED: withdrawn by claimant
  DOCUMENTS_PENDING --> CLOSED: withdrawn by claimant
  CLOSED --> [*]
```

## 5. Roles and access

| Role | Sees | Can do |
|---|---|---|
| Customer | own quotes, policies, claims, payments | quote, propose, pay, claim, endorse, renew |
| Agent/POSP | records they sourced | quote and propose for customers, view commissions |
| Surveyor | claims assigned to them | upload documents, submit survey |
| Claims officer | all claims and policies | drive the claim workflow, clear fraud flags |
| Underwriter | all quotes and policies | verify KYC, approve referred proposals and endorsements, high-value claims |
| Admin | everything | manage users, products, rates, rules, reports |

Object level: django-guardian per-object `view_*` permissions for customers, agents and surveyors; staff roles
have role-wide access. Invisible objects return 404.

## 6. API endpoints (`/api/v1/`)

| Area | Endpoints |
|---|---|
| Ops | `GET /health/`, `GET /health/live/` (unversioned) |
| Docs | `GET /api/schema/`, `GET /api/docs/` |
| Auth | `POST auth/register`, `auth/login`, `auth/refresh`, `auth/logout`; `GET,PATCH auth/me`; `POST auth/me/kyc` |
| Users | `GET,POST users`; `GET users/{id}`; `POST users/{id}/verify-kyc` |
| Products | `GET products`, `products/{code}`; `GET,POST rate-tables`; `GET rate-tables/{id}` |
| Quotes | `GET,POST quotes`; `GET quotes/{id}` |
| Proposals | `GET,POST proposals`; `GET proposals/{id}`; `POST proposals/{id}/review`, `/pay` |
| Policies | `GET policies`, `policies/{id}`, `/versions`, `/document` |
| Payments | `GET payments`, `payments/{id}`; `POST payments/webhook/razorpay`; `POST payments/{id}/simulate-capture` (mock only); `GET refunds` |
| Endorsements | `GET,POST endorsements`; `GET endorsements/{id}`; `POST endorsements/{id}/approve`, `/reject`, `/pay` |
| Renewals | `GET renewals/due`; `POST renewals/{policy_id}/quote` |
| Claims | `GET,POST claims`; `GET claims/{id}`; `POST claims/{id}/request-documents`, `/assign-surveyor`, `/survey`, `/approve`, `/reject`, `/settle`, `/close`, `/withdraw`; `GET,POST claims/{id}/documents`; `GET claims/{id}/documents/{doc_id}/download`; `POST claims/{id}/documents/{doc_id}/verify`; `GET claims/{id}/timeline`, `/history` |
| Commissions | `GET,POST commissions/rules`; `GET commissions/entries`, `commissions/statements`; `POST commissions/statements/generate`, `commissions/statements/{id}/pay` |
| Fraud | `GET fraud/flags`; `POST fraud/flags/{id}/review` |
| Notifications | `GET notifications` |
| Reports | `GET reports/gwp`, `/loss-ratio`, `/claims-tat`, `/renewal-ratio`, `/dashboard` |

## 7. Key decisions taken up front

1. Custom user model is created in Phase 0 (Django requires it before the first migration).
2. Money is `Decimal`, rounded half-up to paise in one place. JSON snapshots store money as strings.
3. External systems (Razorpay, Kafka, SMS, WhatsApp, PDF engine) sit behind small interfaces with fakes.
4. Events use the transactional outbox pattern: at-least-once delivery, consumers dedupe on `event_id`.
5. Lock order is always policy, then claim, to avoid deadlocks.
6. Tax rates, NCB slabs and depreciation are data (rate tables), not code.

## 8. Phases

0 skeleton/infra · 1 accounts, products, quotes · 2 policies, payments, PDF, notifications ·
3 claims · 4 endorsements, renewals, commissions · 5 fraud, events, reports · 6 hardening.

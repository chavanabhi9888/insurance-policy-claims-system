# Security checklist

| Area | In place | Still to do |
|---|---|---|
| Deploy settings | `check --deploy` clean: HTTPS redirect, HSTS, secure cookies, nosniff, frame deny | |
| Secrets | Environment only; prod refuses a short key; `.env` ignored by git and Docker | Secret manager and rotation |
| AuthN | JWT with rotation and blacklist; password validators; login throttle; Nginx limit on admin login | MFA for staff, account lockout |
| AuthZ | Role checks plus object permissions; hidden objects return 404; tested | Periodic permission audit |
| Input | Serializer validation; ORM only, no raw SQL | |
| Uploads | Size, extension and magic-byte checks; random names; authenticated download as attachment | Virus scanning, object storage |
| Payments | HMAC verified over raw body, fail closed, idempotent, amount matched; mock disabled in prod | Real sandbox run |
| PDF | Autoescaped template; external resource fetching disabled | |
| PII | Masked PAN in API; no full Aadhaar; no PII in events; Sentry `send_default_pii=False` | Encrypt PAN at rest; retention policy |
| Audit | Field history on users, policies, claims, documents, flags, endorsements | Tamper-evident storage |
| Abuse | Per-user and anonymous throttles; client IP header overwritten by Nginx | Registration reveals existing emails |
| Supply chain | Version ranges in `requirements.txt` | Lock file with hashes, dependency scanning |

"""Pure red-flag rules over a snapshot of facts. A flag asks for a human look; it decides nothing."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClaimFacts:
    days_since_inception: int
    same_day_claims: int  # other live claims on the same vehicle or policy and incident date
    provider_claims: int  # this claimant at this garage / hospital in a year, including this one
    claims_in_year: int  # this claimant's claims in a year, including this one


@dataclass(frozen=True)
class Thresholds:
    early_claim_days: int
    repeat_provider: int
    frequent_claims: int


@dataclass(frozen=True)
class Hit:
    code: str
    severity: str
    detail: str


def evaluate(facts: ClaimFacts, limits: Thresholds) -> list[Hit]:
    hits = []
    if facts.days_since_inception <= limits.early_claim_days:
        hits.append(Hit("EARLY_CLAIM", "MEDIUM", f"Loss {facts.days_since_inception} days after inception"))
    if facts.same_day_claims:
        hits.append(
            Hit("DUPLICATE_CLAIM", "HIGH", f"{facts.same_day_claims} other claim(s) for the same date")
        )
    if facts.provider_claims >= limits.repeat_provider:
        hits.append(Hit("REPEAT_PROVIDER", "MEDIUM", f"{facts.provider_claims} claims at one provider"))
    if facts.claims_in_year >= limits.frequent_claims:
        hits.append(Hit("HIGH_FREQUENCY", "MEDIUM", f"{facts.claims_in_year} claims within a year"))
    return hits

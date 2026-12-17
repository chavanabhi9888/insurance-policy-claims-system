from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


class RatingError(ValueError):
    """The risk cannot be priced (bad input or missing rate)."""


@dataclass(frozen=True)
class Rule:
    factor: str
    key: str
    min_value: Decimal | None
    max_value: Decimal | None
    value: Decimal


@dataclass(frozen=True)
class RateBook:
    rules: tuple[Rule, ...]

    def find(self, factor: str, *, key: str = "", at: int | Decimal | None = None) -> Decimal | None:
        for rule in self.rules:
            if rule.factor != factor or rule.key != key:
                continue
            if at is not None:
                if rule.min_value is not None and at < rule.min_value:
                    continue
                if rule.max_value is not None and at > rule.max_value:
                    continue
            return rule.value
        return None

    def get(self, factor: str, *, key: str = "", at: int | Decimal | None = None) -> Decimal:
        value = self.find(factor, key=key, at=at)
        if value is None:
            raise RatingError(f"No rate for {factor} (key={key!r}, at={at}).")
        return value


@dataclass(frozen=True)
class AddOnSpec:
    code: str
    name: str
    basis: str  # PERCENT_SUM_INSURED | PERCENT_BASE | FLAT
    rate: Decimal
    max_vehicle_age: int | None = None


@dataclass(frozen=True)
class MotorRisk:
    ex_showroom_price: Decimal
    engine_cc: int
    registration_date: date
    city: str
    ncb_years: int = 0
    declared_idv: Decimal | None = None
    addons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Member:
    relation: str
    date_of_birth: date


@dataclass(frozen=True)
class HealthRisk:
    members: tuple[Member, ...]
    sum_insured: Decimal
    city: str
    addons: tuple[str, ...] = ()


@dataclass(frozen=True)
class PremiumLine:
    code: str
    label: str
    amount: Decimal


@dataclass(frozen=True)
class PremiumResult:
    sum_insured: Decimal  # IDV for motor
    lines: tuple[PremiumLine, ...]
    net_premium: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total_premium: Decimal
    factors: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        """JSON-safe: money as strings, never floats."""
        return {
            "sum_insured": str(self.sum_insured),
            "lines": [{"code": x.code, "label": x.label, "amount": str(x.amount)} for x in self.lines],
            "net_premium": str(self.net_premium),
            "tax_rate": str(self.tax_rate),
            "tax_amount": str(self.tax_amount),
            "total_premium": str(self.total_premium),
            "factors": self.factors,
        }

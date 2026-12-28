"""Home Assistant-independent tariff and billing logic."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Any

D = Decimal

def number(value: Any) -> Decimal:
    try:
        result = D(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Not a decimal number") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("Value must be finite and non-negative")
    return result

def usage_m3(value: Any, unit: str) -> Decimal:
    value = number(value)
    if unit in ("m³", "m3", "㎥"):
        return value
    if unit in ("L", "l"):
        return value / 1000
    raise ValueError("Unsupported water usage unit")

def won(value: Decimal) -> int:
    # Display estimate; municipal bill rounding may differ.
    return int(value.quantize(D("1"), rounding=ROUND_HALF_UP))

@dataclass(frozen=True)
class Tier:
    upper: int | None
    rate: int

@dataclass(frozen=True)
class Tariff:
    region: str
    source: str
    effective: dict[str, str]
    water: dict[str, tuple[Tier, ...]]
    sewer: dict[str, tuple[Tier, ...]]
    base: dict[str, int]
    levy_rate: int | None = None
    levy_source: str | None = None

    def validate(self) -> None:
        if (self.levy_rate is None) != (self.levy_source is None):
            raise ValueError("Incomplete water fund source")
        if self.levy_rate is not None and (type(self.levy_rate) is not int or not 0 <= self.levy_rate <= 100_000 or not self.levy_source.startswith("https://")):
            raise ValueError("Invalid water fund rate")
        if not self.region or not self.source.startswith("https://"):
            raise ValueError("Invalid tariff source")
        if set(self.effective) != {"water", "sewer", "base"}:
            raise ValueError("Incomplete effective dates")
        for value in self.effective.values():
            date.fromisoformat(value)
        if not self.water or set(self.water) != set(self.sewer) or not self.base:
            raise ValueError("Incomplete tariff")
        for categories in (self.water, self.sewer):
            for tiers in categories.values():
                if not tiers or tiers[-1].upper is not None:
                    raise ValueError("Final tier must be open-ended")
                previous = 0
                for i, tier in enumerate(tiers):
                    if type(tier.rate) is not int or not 0 <= tier.rate <= 100_000:
                        raise ValueError("Invalid unit rate")
                    if tier.upper is None:
                        if i != len(tiers) - 1:
                            raise ValueError("Open-ended tier is not last")
                    elif type(tier.upper) is not int or tier.upper <= previous:
                        raise ValueError("Invalid tier ordering")
                    else:
                        previous = tier.upper
        if any(type(n) is not int or not 0 <= n <= 100_000_000 for n in self.base.values()):
            raise ValueError("Invalid fixed charge")

    def to_dict(self) -> dict:
        def encode(categories):
            return {k: [[t.upper, t.rate] for t in v] for k, v in categories.items()}
        return {"region": self.region, "source": self.source, "effective": self.effective,
                "water": encode(self.water), "sewer": encode(self.sewer), "base": self.base,
                "levy_rate": self.levy_rate, "levy_source": self.levy_source}

    @classmethod
    def from_dict(cls, data: dict) -> "Tariff":
        def decode(categories):
            return {k: tuple(Tier(*t) for t in v) for k, v in categories.items()}
        result = cls(data["region"], data["source"], data["effective"],
                     decode(data["water"]), decode(data["sewer"]), data["base"],
                     data.get("levy_rate"), data.get("levy_source"))
        result.validate()
        return result

def progressive(volume: Decimal, tiers: tuple[Tier, ...]) -> Decimal:
    volume = number(volume)
    lower = D(0)
    total = D(0)
    for tier in tiers:
        upper = volume if tier.upper is None else min(volume, D(tier.upper))
        total += max(D(0), upper - lower) * tier.rate
        if tier.upper is None or volume <= tier.upper:
            break
        lower = D(tier.upper)
    return total

def calculate(tariff: Tariff, volume: Decimal, category: str, diameter: str,
              base_override: Decimal | None = None, sewer_enabled: bool = True,
              levy_rate: Decimal | None = None) -> dict[str, int | None]:
    volume = number(volume)
    water = progressive(volume, tariff.water[category])
    sewer = progressive(volume, tariff.sewer[category]) if sewer_enabled else D(0)
    base = D(tariff.base[diameter]) if base_override is None else number(base_override)
    levy = None if levy_rate is None else volume * number(levy_rate)
    subtotal = water + sewer + base
    return {"water": won(water), "sewer": won(sewer), "base": won(base),
            "levy": None if levy is None else won(levy), "subtotal": won(subtotal),
            "total": None if levy is None else won(subtotal + levy)}

def ensure_safe_update(current: Tariff, candidate: Tariff, today: date) -> None:
    candidate.validate()
    if (candidate.region, candidate.source) != (current.region, current.source):
        raise ValueError("Region/source changed")
    if current.levy_source is not None and candidate.levy_source != current.levy_source:
        raise ValueError("Water fund source missing or changed")
    if current.levy_rate is not None and candidate.levy_rate != current.levy_rate:
        raise ValueError("Water fund rate changed without a verified effective date; review required")
    if set(candidate.water) != set(current.water) or set(candidate.base) != set(current.base):
        raise ValueError("Category or meter set changed; review required")
    for key in ("water", "sewer", "base"):
        earlier = date.fromisoformat(current.effective[key])
        newer = date.fromisoformat(candidate.effective[key])
        if newer < earlier or newer > today:
            raise ValueError("Tariff date rollback/future date")
        if newer == earlier and getattr(candidate, key) != getattr(current, key):
            raise ValueError("Tariff changed without a new effective date; review required")

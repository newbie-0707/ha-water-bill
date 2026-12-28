"""Pure monthly billing-period accounting for a lifetime water meter."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from .model import D, number


def period_bounds(now: datetime, day: int) -> tuple[datetime, datetime]:
    """Local midnight, clamping 29–31 to the last day of shorter months."""
    if now.tzinfo is None or not 1 <= day <= 31:
        raise ValueError("A local aware datetime and reading day 1–31 are required")
    def boundary(offset: int) -> datetime:
        year, month = divmod(now.year * 12 + now.month - 1 + offset, 12)
        month += 1
        return datetime.combine(date(year, month, min(day, monthrange(year, month)[1])),
                                time.min, tzinfo=now.tzinfo)
    start = boundary(0)
    return (boundary(-1), start) if now < start else (start, boundary(1))


@dataclass(frozen=True)
class MeterPeriod:
    start: date
    last_total: Decimal
    volume: Decimal
    complete: bool
    previous: Decimal | None = None

    def dump(self) -> dict:
        return {"start": self.start.isoformat(), "last_total": str(self.last_total),
                "volume": str(self.volume), "complete": self.complete,
                "previous": None if self.previous is None else str(self.previous)}

    @classmethod
    def load(cls, data: dict) -> "MeterPeriod":
        if type(data["complete"]) is not bool:
            raise ValueError("Invalid completeness")
        return cls(date.fromisoformat(data["start"]), number(data["last_total"]),
                   number(data["volume"]), data["complete"],
                   None if data["previous"] is None else number(data["previous"]))


def observe(old: MeterPeriod | None, now: datetime, day: int, total: Decimal,
            initial: Decimal | None = None, live_boundary: bool = False) -> MeterPeriod:
    """Account for lifetime-meter deltas without inventing pre-installation usage.

    A sampled live boundary is approximate to the meter's reporting resolution.
    A missed boundary cannot be reconstructed from a single lifetime total.
    """
    total = number(total)
    start, _ = period_bounds(now, day)
    near_boundary = timedelta(0) <= now.astimezone(start.tzinfo) - start <= timedelta(minutes=1)
    if old is None:
        seeded = initial is not None
        if seeded:
            initial = number(initial)
            if initial > total:
                raise ValueError("Initial usage exceeds lifetime meter")
        return MeterPeriod(start.date(), total, initial if seeded else D(0),
                           seeded or (live_boundary and near_boundary))
    if old.start > start.date():
        raise ValueError("Clock moved backwards across billing periods")
    if old.start == start.date():
        if total < old.last_total:
            # Meter reset/replacement: keep known volume, don't guess missing water.
            return MeterPeriod(old.start, old.last_total, old.volume, False, old.previous)
        return MeterPeriod(old.start, total, old.volume + total - old.last_total,
                           old.complete, old.previous)
    previous_start, _ = period_bounds(start - timedelta(microseconds=1), day)
    if (live_boundary and near_boundary and old.start == previous_start.date()
            and total >= old.last_total):
        previous = old.volume + total - old.last_total if old.complete else None
        return MeterPeriod(start.date(), total, D(0), True, previous)
    # Offline/unavailable or skipped month: current baseline begins now.
    return MeterPeriod(start.date(), total, D(0), False)

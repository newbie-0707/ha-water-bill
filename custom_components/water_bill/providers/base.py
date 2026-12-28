"""Contract implemented by each city-specific provider."""
from datetime import date
from typing import Protocol
from ..model import Tariff

class Provider(Protocol):
    region: str
    name: str
    source: str
    # Provider may implement its own HTML/API/PDF fetch strategy later.
    def parse(self, document: str, today: date) -> Tariff: ...

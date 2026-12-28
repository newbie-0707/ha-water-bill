"""Add additional city-specific providers here, without modifying the calculator."""
from .gumi import GumiProvider
from .base import Provider

PROVIDERS: dict[str, Provider] = {
    p.region: p for p in (GumiProvider(),)
}

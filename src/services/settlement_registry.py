"""Resolve merchant settlement ownership from the Role 2 YAML registry."""

from functools import lru_cache
from pathlib import Path
from typing import Final, Literal, cast

SettlementSource = Literal["internal", "merchant_third_party"]

SETTLEMENT_REGISTRY_FILE: Final = Path(__file__).resolve().parents[2] / "data" / "settlement_registry.yaml"
VALID_SETTLEMENT_SOURCES: Final = frozenset({"internal", "merchant_third_party"})


class SettlementRegistryError(ValueError):
    """Raised when the settlement registry contains invalid configuration."""


@lru_cache(maxsize=1)
def load_settlement_registry(path: Path = SETTLEMENT_REGISTRY_FILE) -> dict[str, SettlementSource]:
    """Load and validate the flat merchant-to-source YAML mapping."""
    registry: dict[str, SettlementSource] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.split("#", maxsplit=1)[0].strip()
        if not line:
            continue

        merchant_id, separator, raw_source = line.partition(":")
        merchant_id = merchant_id.strip()
        source = raw_source.strip()
        if not separator or not merchant_id or source not in VALID_SETTLEMENT_SOURCES:
            raise SettlementRegistryError(f"Invalid settlement registry entry at line {line_number}")
        if merchant_id in registry:
            raise SettlementRegistryError(f"Duplicate merchant_id at line {line_number}")

        registry[merchant_id] = cast(SettlementSource, source)

    return registry


def get_settlement_source(merchant_id: str | None) -> SettlementSource | None:
    """Return the configured source for a merchant, or ``None`` when unregistered."""
    if merchant_id is None:
        return None
    return load_settlement_registry().get(merchant_id)

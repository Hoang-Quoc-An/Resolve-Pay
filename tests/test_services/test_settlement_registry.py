"""Tests for merchant settlement-source resolution."""

from pathlib import Path

import pytest

from src.services.settlement_registry import (
    SettlementRegistryError,
    get_settlement_source,
    load_settlement_registry,
)


def test_default_registry_resolves_internal_and_third_party_merchants():
    assert get_settlement_source("m_772") == "internal"
    assert get_settlement_source("m_ext_01") == "merchant_third_party"
    assert get_settlement_source("m_unknown") is None
    assert get_settlement_source(None) is None


def test_registry_rejects_invalid_source(tmp_path: Path):
    registry_path = tmp_path / "invalid-registry.yaml"
    registry_path.write_text("m_772: unsupported\n", encoding="utf-8")

    with pytest.raises(SettlementRegistryError, match="line 1"):
        load_settlement_registry(registry_path)


def test_registry_rejects_duplicate_merchant(tmp_path: Path):
    registry_path = tmp_path / "duplicate-registry.yaml"
    registry_path.write_text("m_772: internal\nm_772: merchant_third_party\n", encoding="utf-8")

    with pytest.raises(SettlementRegistryError, match="Duplicate merchant_id"):
        load_settlement_registry(registry_path)

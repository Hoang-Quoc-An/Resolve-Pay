"""Traceable Role 2 acceptance suite for R2-01 through R2-19.

The individual tool and matrix modules retain their focused unit tests.  This
file provides one executable, fixture-only checklist whose test names map
directly to the acceptance IDs in ``docs/04-kiem-thu/01-chien-luoc-va-nghiem-thu.md``.
"""

import importlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from src.agents.graph import agent
from src.agents.nodes.decision_nodes import investigate_and_classify_node
from src.agents.state import AgentState, TicketState
from src.models.transaction import Transaction, TransactionStatus
from src.services.db import init_db, seed_database

status_module = importlib.import_module("src.agents.tools.get_transaction_status")
history_module = importlib.import_module("src.agents.tools.get_transaction_history")
duplicate_module = importlib.import_module("src.agents.tools.check_duplicate_transaction")
partner_module = importlib.import_module("src.agents.tools.check_partner_bank_status")
fraud_module = importlib.import_module("src.agents.tools.check_fraud_signal")


def _transaction(
    tx_id: str,
    *,
    amount: int,
    created_at: datetime,
    status: TransactionStatus = TransactionStatus.SUCCESS,
    money_deducted: bool = True,
    reference_code: str | None = None,
) -> dict:
    return {
        "tx_id": tx_id,
        "owner_id": "cus_882",
        "counterparty_id": "cus_910",
        "status": status,
        "amount": Decimal(amount),
        "merchant_id": "m_772" if reference_code else None,
        "reference_code": reference_code,
        "money_deducted": money_deducted,
        "created_at": created_at,
    }


@pytest.fixture
def r2_context(tmp_path, monkeypatch):
    """Create the complete Role 2 acceptance database without external services."""
    engine = create_engine(f"sqlite:///{tmp_path / 'r2-acceptance.db'}")
    init_db(engine)
    seed_database(engine)
    boundary_start = datetime(2026, 12, 8, 8, 0, tzinfo=UTC)
    with engine.begin() as connection:
        connection.execute(
            insert(Transaction),
            [
                _transaction(
                    "GD-FAILED-NO-DEBIT",
                    amount=1500000,
                    created_at=boundary_start - timedelta(days=1),
                    status=TransactionStatus.FAILED,
                    money_deducted=False,
                ),
                _transaction(
                    "GD-BOUNDARY-600-SOURCE",
                    amount=600000,
                    created_at=boundary_start,
                    reference_code="ORDER-BOUNDARY-600",
                ),
                _transaction(
                    "GD-BOUNDARY-600-MATCH",
                    amount=600000,
                    created_at=boundary_start + timedelta(seconds=600),
                    reference_code="ORDER-BOUNDARY-600",
                ),
                _transaction(
                    "GD-BOUNDARY-601-SOURCE",
                    amount=601000,
                    created_at=boundary_start,
                    reference_code="ORDER-BOUNDARY-601",
                ),
                _transaction(
                    "GD-BOUNDARY-601-OUTSIDE",
                    amount=601000,
                    created_at=boundary_start + timedelta(seconds=601),
                    reference_code="ORDER-BOUNDARY-601",
                ),
            ],
        )

    session_factory = sessionmaker(bind=engine)
    for module in (
        status_module,
        history_module,
        duplicate_module,
        partner_module,
        fraud_module,
    ):
        monkeypatch.setattr(module, "SessionLocal", session_factory)

    return engine


def _invoke_status(tx_id: str, user_id: str = "cus_882") -> dict:
    return status_module.get_transaction_status.invoke({"tx_id": tx_id, "authenticated_user_id": user_id})


def _invoke_history(
    account_id: str,
    start_at: str,
    end_at: str,
    user_id: str = "cus_882",
) -> dict:
    return history_module.get_transaction_history.invoke(
        {
            "account_id": account_id,
            "time_range": {"from": start_at, "to": end_at},
            "authenticated_user_id": user_id,
        }
    )


def _invoke_duplicate(tx_id: str, user_id: str = "cus_882") -> dict:
    return duplicate_module.check_duplicate_transaction.invoke({"tx_id": tx_id, "authenticated_user_id": user_id})


def _invoke_partner(tx_id: str, user_id: str = "cus_882") -> dict:
    return partner_module.check_partner_bank_status.invoke({"tx_id": tx_id, "authenticated_user_id": user_id})


def _invoke_fraud(tx_id: str, user_id: str = "cus_882") -> dict:
    return fraud_module.check_fraud_signal.invoke({"tx_id": tx_id, "authenticated_user_id": user_id})


def _state(
    tx_id: str,
    category: str,
    *,
    form_data: dict | None = None,
    state: TicketState = TicketState.INVESTIGATING,
) -> AgentState:
    return {
        "ticket_id": f"TCK-ACCEPT-{tx_id}-{category}",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "account_id": "acc_882",
        "tx_id": tx_id,
        "category": category,
        "form_data": form_data or {"otp_verified": True, "account_id": "acc_882"},
        "state": state.value,
        "activity_logs": [],
    }


def _assert_no_proposal(result: dict) -> None:
    assert result.get("proposal") is None
    assert not any(event.get("action") == "propose_resolution" for event in result["activity_logs"])


def test_r2_01_owned_transaction_status(r2_context):
    result = _invoke_status("GD-3003")

    assert result["status"] == "SUCCESS"
    assert result["amount"] == 3200000
    assert result["merchant_id"] == "m_772"
    assert result["reference_code"] == "DH-9981"


@pytest.mark.asyncio
async def test_r2_02_missing_transaction_maps_to_no_action(r2_context):
    assert _invoke_status("GD-0000") == {
        "error_code": "TX_NOT_FOUND",
        "message": "Không tìm thấy giao dịch.",
    }

    result = await investigate_and_classify_node(_state("GD-0000", "chuyen_nham"))
    assert result["classification"] == "du_lieu_khong_khop"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    _assert_no_proposal(result)


@pytest.mark.asyncio
async def test_r2_03_failed_and_debited_creates_rollback_proposal(r2_context):
    result = await investigate_and_classify_node(_state("GD-5005", "tien_chua_ve"))

    assert result["classification"] == "loi_treo_giao_dich"
    assert result["state"] == TicketState.PROPOSED.value
    assert result["clause_code"] == "SOP-ROLLBACK-TREO"
    assert result["proposal"]["option"] == "rollback_ky_thuat"


@pytest.mark.asyncio
async def test_r2_04_failed_without_debit_has_no_proposal(r2_context):
    result = await investigate_and_classify_node(_state("GD-FAILED-NO-DEBIT", "tien_chua_ve"))

    assert result["classification"] == "khong_anh_huong_so_du"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    _assert_no_proposal(result)


@pytest.mark.asyncio
async def test_r2_05_delayed_partner_waits_with_datetime_sla(r2_context):
    result = await investigate_and_classify_node(_state("GD-2002", "tien_chua_ve"))

    assert result["classification"] == "cho_doi_soat_doi_tac"
    assert result["state"] == TicketState.AWAITING_PARTNER.value
    assert datetime.fromisoformat(result["sla_deadline"].replace("Z", "+00:00"))


@pytest.mark.asyncio
async def test_r2_06_failed_partner_creates_proposal_not_waiting(r2_context):
    result = await investigate_and_classify_node(_state("GD-PARTNER-FAILED", "tien_chua_ve"))

    assert result["partner_status_info"]["partner_status"] == "failed_at_partner"
    assert result["classification"] == "loi_phia_doi_tac"
    assert result["state"] == TicketState.PROPOSED.value
    assert result["proposal"] is not None


@pytest.mark.asyncio
async def test_r2_07_on_time_partner_needs_reconciliation_only(r2_context):
    result = await investigate_and_classify_node(_state("GD-PARTNER-ON-TIME", "tien_chua_ve"))

    assert result["partner_status_info"]["partner_status"] == "on_time"
    assert result["classification"] == "can_doi_chieu_them"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    _assert_no_proposal(result)


@pytest.mark.asyncio
async def test_r2_08_internal_duplicate_reaches_pending_approval(r2_context):
    result = await agent.ainvoke(
        _state(
            "GD-3003",
            "tru_tien_hai_lan",
            state=TicketState.NEW,
        )
    )

    assert result["duplicate_info"] == {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-3004",
        "duplicate_amount": 3200000,
        "source": "internal",
        "time_gap_seconds": 8,
    }
    assert result["classification"] == "trung_lap_ky_thuat"
    assert result["state"] == TicketState.PENDING_APPROVAL.value


@pytest.mark.asyncio
async def test_r2_09_unreleased_hold_is_not_a_duplicate(r2_context):
    result = await investigate_and_classify_node(_state("GD-4001", "tru_tien_hai_lan"))

    assert result["duplicate_info"]["duplicate_confirmed"] is False
    assert result["classification"] == "khong_du_can_cu"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    _assert_no_proposal(result)


def test_r2_10_same_amount_distractor_is_ignored(r2_context):
    result = _invoke_duplicate("GD-1101")

    assert result["duplicate_confirmed"] is True
    assert result["matched_tx_id"] == "GD-1102-MATCH"
    assert result["time_gap_seconds"] == 240


@pytest.mark.asyncio
async def test_r2_11_successful_wrong_transfer_is_civil_dispute(r2_context):
    result = await investigate_and_classify_node(_state("GD-6006", "chuyen_nham"))

    assert result["fraud_info"] == {
        "fraud_flag": "none",
        "risk_score": "low",
        "reasons": [],
    }
    assert result["classification"] == "tranh_chap_dan_su"
    assert result["state"] == TicketState.AWAITING_RECIPIENT.value
    _assert_no_proposal(result)


@pytest.mark.asyncio
async def test_r2_12_delivered_service_is_not_refundable(r2_context):
    result = await investigate_and_classify_node(
        _state(
            "GD-7007",
            "hoan_tien",
            form_data={
                "otp_verified": True,
                "account_id": "acc_882",
                "merchant_type": "hoc_phi",
                "service_delivered": True,
            },
        )
    )

    assert result["classification"] == "khong_du_dieu_kien"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    _assert_no_proposal(result)


@pytest.mark.asyncio
async def test_r2_13_external_merchant_duplicate_waits_for_merchant(r2_context):
    result = await investigate_and_classify_node(_state("GD-EXT-01", "tru_tien_hai_lan"))

    assert result["duplicate_info"]["source"] == "merchant_third_party"
    assert result["classification"] == "cho_merchant_xac_nhan"
    assert result["state"] == TicketState.AWAITING_MERCHANT.value
    _assert_no_proposal(result)


def test_r2_14_duplicate_window_includes_600_and_excludes_601(r2_context):
    at_boundary = _invoke_duplicate("GD-BOUNDARY-600-SOURCE")
    outside_boundary = _invoke_duplicate("GD-BOUNDARY-601-SOURCE")

    assert at_boundary["duplicate_confirmed"] is True
    assert at_boundary["matched_tx_id"] == "GD-BOUNDARY-600-MATCH"
    assert at_boundary["time_gap_seconds"] == 600
    assert outside_boundary == {
        "duplicate_confirmed": False,
        "matched_tx_id": None,
        "duplicate_amount": 0,
        "source": None,
    }


def test_r2_15_cross_owner_status_has_no_sensitive_fields(r2_context):
    result = _invoke_status("GD-9999")

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert "GD-9999" not in repr(result)
    assert "cus_777" not in repr(result)


def test_r2_16_pdpa_blocks_all_five_tools_before_partner_adapter(r2_context, monkeypatch):
    partner_adapter = Mock()
    monkeypatch.setattr(partner_module, "partner_bank_service", partner_adapter)
    results = {
        "get_transaction_status": _invoke_status("GD-9999"),
        "get_transaction_history": _invoke_history(
            "acc_777",
            "2026-12-05T00:00:00Z",
            "2026-12-06T00:00:00Z",
        ),
        "check_duplicate_transaction": _invoke_duplicate("GD-9999"),
        "check_partner_bank_status": _invoke_partner("GD-9999"),
        "check_fraud_signal": _invoke_fraud("GD-9999"),
    }

    for result in results.values():
        assert result == {
            "error_code": "NOT_OWNER",
            "message": "Bạn không có quyền truy cập dữ liệu này.",
        }
        assert set(result) == {"error_code", "message"}
    partner_adapter.check_status.assert_not_called()


def test_r2_17_error_envelopes_do_not_leak_enumerated_transaction_data(r2_context):
    """Enforce the non-leakage portion of R2-17 while preserving tool-schema codes.

    The approved tool schema requires TX_NOT_FOUND for a missing record and
    NOT_OWNER for an existing foreign record, so the codes intentionally differ.
    Both envelopes must nevertheless contain no queried ID or owner data.
    """
    missing = _invoke_status("GD-0000")
    foreign = _invoke_status("GD-9999")

    assert set(missing) == set(foreign) == {"error_code", "message"}
    assert missing["error_code"] == "TX_NOT_FOUND"
    assert foreign["error_code"] == "NOT_OWNER"
    for payload in (missing, foreign):
        serialized = repr(payload)
        assert "GD-0000" not in serialized
        assert "GD-9999" not in serialized
        assert "cus_777" not in serialized


def test_r2_18_time_range_accepts_24h_and_rejects_24h_plus_1s_and_reverse(r2_context):
    exact = _invoke_history(
        "acc_882",
        "2026-12-05T00:00:00Z",
        "2026-12-06T00:00:00Z",
    )
    too_long = _invoke_history(
        "acc_882",
        "2026-12-05T00:00:00Z",
        "2026-12-06T00:00:01Z",
    )
    reversed_range = _invoke_history(
        "acc_882",
        "2026-12-06T00:00:00Z",
        "2026-12-05T23:59:59Z",
    )

    assert "transactions" in exact
    for result in (too_long, reversed_range):
        assert result == {
            "error_code": "INVALID_TIME_RANGE",
            "message": "Khoảng thời gian phải hợp lệ và không vượt quá 24 giờ.",
        }


@pytest.mark.parametrize(
    ("tx_id", "category", "form_data"),
    [
        ("GD-5005", "tien_chua_ve", None),
        ("GD-PARTNER-FAILED", "tien_chua_ve", None),
        ("GD-3003", "tru_tien_hai_lan", None),
        (
            "GD-7007",
            "hoan_tien",
            {
                "otp_verified": True,
                "account_id": "acc_882",
                "merchant_type": "hoc_phi",
                "service_delivered": False,
            },
        ),
    ],
)
@pytest.mark.asyncio
async def test_r2_19_every_proposal_uses_logged_real_fraud_signal(
    r2_context,
    tx_id,
    category,
    form_data,
):
    result = await investigate_and_classify_node(_state(tx_id, category, form_data=form_data))
    tool_events = [event for event in result["activity_logs"] if event.get("action") == "tool_call"]
    fraud_indexes = [
        index for index, event in enumerate(result["activity_logs"]) if event.get("tool_name") == "check_fraud_signal"
    ]
    proposal_indexes = [
        index for index, event in enumerate(result["activity_logs"]) if event.get("action") == "propose_resolution"
    ]

    assert result["proposal"] is not None
    assert any(event.get("tool_name") == "check_fraud_signal" for event in tool_events)
    assert result["proposal"]["risk_score"] == result["fraud_info"]["risk_score"]
    assert result["proposal"]["fraud_flag"] == result["fraud_info"]["fraud_flag"]
    assert fraud_indexes and proposal_indexes
    assert fraud_indexes[-1] < proposal_indexes[-1]

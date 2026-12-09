"""Trạng thái nghiệp vụ phải sống sót qua restart tiến trình.

Deploy trên hạ tầng container (Render) tái khởi động thường xuyên. Nếu ticket và
proposal chỉ nằm trong bộ nhớ, mỗi lần restart sẽ mất hồ sơ đang xử lý trong khi
bản ghi SQL vẫn chặn khách tạo lại.
"""

from datetime import UTC, datetime

import pytest

from src.agents.state import FraudFlag, ProposalStatus, RiskScore
from src.models.customer import Customer
from src.models.schemas import RefundProposal
from src.models.ticket import Ticket
from src.services.approval_service import (
    _proposals_db,
    clear_approval_store,
    load_seed_data,
    register_proposal,
)
from src.services.db import SessionLocal, engine, init_db
from src.services.state_machine import ticket_repo


@pytest.fixture(autouse=True)
def _clean_state():
    init_db(engine)
    clear_approval_store()
    ticket_repo.clear()
    yield
    clear_approval_store()
    ticket_repo.clear()


def _persist_ticket(ticket_id: str) -> None:
    now = datetime.now(UTC)
    with SessionLocal.begin() as db:
        if db.get(Customer, "cus_882") is None:
            db.add(Customer(customer_id="cus_882", phone_number="0901234567", full_name="Demo"))
        db.merge(
            Ticket(
                ticket_id=ticket_id,
                customer_id="cus_882",
                tx_id=None,
                category="tru_tien_hai_lan",
                reason_code="trung_2_lan_cung_don",
                form_data={"note": "ghi chú của khách"},
                classification="trung_lap_ky_thuat",
                state="PENDING_APPROVAL",
                clause_code="SOP-DUP-INTERNAL",
                evidence=["matched_tx_GD-3004"],
                appeal_count=0,
                created_at=now,
                updated_at=now,
            )
        )


def test_ticket_is_rehydrated_from_sql_after_memory_loss():
    _persist_ticket("TCK-RESTART-01")
    ticket_repo.clear()  # mô phỏng tiến trình khởi động lại

    ticket = ticket_repo.get_ticket("TCK-RESTART-01")

    assert ticket is not None
    assert ticket["customer_id"] == "cus_882"
    assert ticket["state"] == "PENDING_APPROVAL"
    assert ticket["classification"] == "trung_lap_ky_thuat"
    assert ticket["clause_code"] == "SOP-DUP-INTERNAL"
    assert ticket["evidence"] == ["matched_tx_GD-3004"]


def test_unknown_ticket_still_returns_none():
    assert ticket_repo.get_ticket("TCK-KHONG-TON-TAI") is None


def test_proposal_survives_reload_from_configured_database():
    register_proposal(
        RefundProposal(
            proposal_id="RP-RESTART-01",
            ticket_id="TCK-RESTART-01",
            amount=3200000,
            option="hoan_tien_giao_dich_trung",
            risk_score=RiskScore.LOW,
            fraud_flag=FraudFlag.NONE,
            recommended_tier="L3",
            status=ProposalStatus.AWAITING_APPROVAL,
            evidence=["matched_tx_GD-3004"],
        )
    )

    _proposals_db.clear()  # mô phỏng mất bộ nhớ, giữ nguyên dữ liệu đã persist
    load_seed_data()

    restored = _proposals_db["RP-RESTART-01"]
    assert restored.amount == 3200000
    assert restored.status == ProposalStatus.AWAITING_APPROVAL
    assert restored.evidence == ["matched_tx_GD-3004"]


def test_hydrated_ticket_keeps_the_context_the_engine_needs():
    """Ticket dựng lại từ SQL phải đủ ngữ cảnh để engine điều tra lại được.

    Thiếu `otp_verified` hoặc `account_id`, engine hiểu nhầm là xác thực thất bại
    và ca hợp lệ của khách bị đẩy sai nhánh sau mỗi lần restart.
    """
    now = datetime.now(UTC)
    with SessionLocal.begin() as db:
        if db.get(Customer, "cus_882") is None:
            db.add(
                Customer(
                    customer_id="cus_882",
                    phone_number="0901234567",
                    full_name="Demo",
                    kyc_status="verified",
                    created_at=now,
                )
            )
        db.merge(
            Ticket(
                ticket_id="TCK-CTX-01",
                customer_id="cus_882",
                tx_id="GD-3003",
                category="tru_tien_hai_lan",
                reason_code="trung_2_lan_cung_don",
                # Bản ghi cũ được tạo trước khi hai trường này được lưu xuống SQL.
                form_data={"note": "", "attachment": []},
                state="PENDING_HUMAN_REVIEW",
                appeal_count=0,
                created_at=now,
                updated_at=now,
            )
        )
    ticket_repo.clear()

    ticket = ticket_repo.get_ticket("TCK-CTX-01")

    assert ticket is not None
    assert ticket["form_data"]["otp_verified"] is True
    assert ticket["account_id"], "thiếu account_id thì mọi tool đọc giao dịch đều fail owner guard"


def test_identity_gap_mid_investigation_goes_to_human_not_a_crash():
    """Không còn ném ValueError vì chuyển trạng thái không hợp lệ."""
    import asyncio

    from src.agents.nodes.decision_nodes import verify_identity_node

    result = asyncio.run(
        verify_identity_node(
            {
                "ticket_id": "TCK-CTX-02",
                "state": "INVESTIGATING",
                "form_data": {},
                "activity_logs": [],
            }
        )
    )

    assert result["state"] == "PENDING_HUMAN_REVIEW"


def test_identity_failure_at_intake_still_closes_the_ticket():
    import asyncio

    from src.agents.nodes.decision_nodes import verify_identity_node

    result = asyncio.run(
        verify_identity_node(
            {
                "ticket_id": "TCK-CTX-03",
                "state": "NEW",
                "form_data": {"otp_verified": False},
                "activity_logs": [],
            }
        )
    )

    assert result["state"] == "CLOSED"
    assert "OTP" in result["error"]

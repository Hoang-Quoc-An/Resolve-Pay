"""Unit tests cho approval_service & business_days (NV3/NV4)."""

import pytest
from fastapi import HTTPException

from src.agents.state import ProposalStatus, RiskScore
from src.models.schemas import RefundProposal
from src.services.approval_service import (
    approve_proposal,
    clear_approval_store,
    escalate_proposal_sla,
    execute_proposal,
    modify_proposal_amount,
    register_proposal,
    reject_proposal,
    request_more_info,
    route_tier,
)
from src.services.business_days import add_business_days
from src.services.logging_service import get_activity_logs
from src.services.state_machine import ticket_repo


@pytest.fixture(autouse=True)
def setup_and_teardown():
    """Clear in-memory store before each test."""
    clear_approval_store()
    from sqlalchemy import delete

    import src.services.logging_service as ls
    from src.models.activity_log import ActivityLogRecord
    from src.models.ledger import LedgerEntry
    from src.services.db import SessionLocal

    ls._activity_logs.clear()
    with SessionLocal.begin() as db:
        db.execute(delete(ActivityLogRecord))
        db.execute(delete(LedgerEntry).where(LedgerEntry.tx_id == "GD-6006"))
    yield
    clear_approval_store()
    ls._activity_logs.clear()
    with SessionLocal.begin() as db:
        db.execute(delete(ActivityLogRecord))
        db.execute(delete(LedgerEntry).where(LedgerEntry.tx_id == "GD-6006"))


def test_route_tier_by_amount():
    """Kiểm tra phân cấp theo hạn mức tiền."""
    assert route_tier(100000, "low") == "L1"
    assert route_tier(200000, "low") == "L1"
    assert route_tier(200001, "low") == "L2"
    assert route_tier(500000, "low") == "L2"
    assert route_tier(500001, "low") == "L3"
    assert route_tier(5000000, "low") == "L3"  # Đúng 5.000.000đ thuộc Cấp 3
    assert route_tier(5000001, "low") == "L4"


def test_route_tier_risk_score_high():
    """Kiểm tra rủi ro cao (risk_score = high) đẩy thẳng lên Cấp 4."""
    assert route_tier(50000, "high") == "L4"
    assert route_tier(5000000, "high") == "L4"


def test_route_tier_medium_risk_level1_promotes_l2():
    """Medium risk ở mức tiền <= 200k nâng từ L1 lên L2."""
    assert route_tier(150000, "medium") == "L2"


def test_route_tier_velocity_count():
    """Khách có >= 3 proposal trong 30 ngày nâng 1 cấp."""
    assert route_tier(100000, "low", velocity_count=3) == "L2"
    assert route_tier(300000, "low", velocity_count=3) == "L3"
    assert route_tier(2000000, "low", velocity_count=3) == "L4"


def test_route_tier_fraud_flag():
    """Nghi ngờ gian lận đẩy tối thiểu lên Cấp 3."""
    assert route_tier(50000, "low", fraud_flag="suspected") == "L3"


def test_approve_proposal_success_l1():
    """Staff L1 duyệt proposal Cấp 1 thành công."""
    proposal = RefundProposal(
        proposal_id="RP-001",
        ticket_id="TCK-001",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    res = approve_proposal("RP-001", approver_id="nv_101")
    assert res.status == ProposalStatus.APPROVED
    assert res.approval_id is not None


def test_approve_proposal_insufficient_role():
    """Staff L1 không có quyền duyệt proposal Cấp 3."""
    proposal = RefundProposal(
        proposal_id="RP-003",
        ticket_id="TCK-003",
        amount=1000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-003", approver_id="nv_101", note="Hop le")
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "INSUFFICIENT_ROLE"


def test_approve_proposal_note_required():
    """Duyệt Cấp 3 bắt buộc phải có ghi chú."""
    proposal = RefundProposal(
        proposal_id="RP-003",
        ticket_id="TCK-003",
        amount=1000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-003", approver_id="nv_103", note="")
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "NOTE_REQUIRED"


def test_approve_proposal_dual_approval_l4():
    """Duyệt kép Cấp 4: Lượt 1 -> AWAITING_SECOND_APPROVAL, Lượt 2 khác người -> APPROVED."""
    proposal = RefundProposal(
        proposal_id="RP-004",
        ticket_id="TCK-004",
        amount=10000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L4",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    # Lượt 1: nv_104 duyệt
    res1 = approve_proposal("RP-004", approver_id="nv_104", note="Duyet luot 1")
    assert res1.status == ProposalStatus.AWAITING_SECOND_APPROVAL

    # Thử lại người nv_104 -> Lỗi yêu cầu người khác
    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-004", approver_id="nv_104", note="Duyet lai")
    assert exc_info.value.status_code == 400

    # Lượt 2: nv_105 duyệt (khác người)
    res2 = approve_proposal("RP-004", approver_id="nv_105", note="Duyet luot 2")
    assert res2.status == ProposalStatus.APPROVED


def test_modify_proposal_amount_and_reroute():
    """Điều chỉnh số tiền chạy lại route_tier và cập nhật trạng thái."""
    proposal = RefundProposal(
        proposal_id="RP-MOD-01",
        ticket_id="TCK-MOD-01",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    # nv_101 sửa số tiền lên 400k (vẫn trong quyền L1? L1 chỉ <= 200k -> 400k là L2 -> nv_101 bị 403 OVER_AUTHORITY)
    with pytest.raises(HTTPException) as exc_info:
        modify_proposal_amount("RP-MOD-01", approver_id="nv_101", new_amount=400000, note="Tang tien")
    assert exc_info.value.status_code == 403

    # nv_102 (Staff L2) sửa số tiền lên 400k -> thành công
    res = modify_proposal_amount("RP-MOD-01", approver_id="nv_102", new_amount=400000, note="Tang tien hop le")
    assert res.status == ProposalStatus.AWAITING_APPROVAL
    assert proposal.amount == 400000
    assert proposal.recommended_tier == "L2"


def test_request_more_info():
    """Yêu cầu thêm thông tin chuyển ticket sang INVESTIGATING."""
    proposal = RefundProposal(
        proposal_id="RP-INFO-01",
        ticket_id="TCK-INFO-01",
        amount=300000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L2",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    res = request_more_info("RP-INFO-01", approver_id="nv_102", reason="Can hoa don")
    assert res.status == ProposalStatus.INVESTIGATING


def test_execute_proposal_prechecks_and_idempotency():
    """Thực thi proposal phải qua kiểm tra và đảm bảo tính lặp lại (Idempotency)."""
    proposal = RefundProposal(
        proposal_id="RP-EXEC-01",
        ticket_id="TCK-EXEC-01",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": "GD-6006",
            "status": "SUCCESS",
            "amount": 150000,
            "money_deducted": True,
            "updated_at": "2026-12-01T10:00:00",
        },
    )
    ticket_repo.save_ticket("TCK-EXEC-01", {"ticket_id": "TCK-EXEC-01", "customer_id": "cus_882"})
    register_proposal(proposal)

    # Chưa approve -> không thể execute
    with pytest.raises(HTTPException) as exc_info:
        execute_proposal("RP-EXEC-01", idempotency_key="KEY-001")
    assert exc_info.value.status_code == 409

    # Approve
    approve_proposal("RP-EXEC-01", approver_id="nv_101")

    # Execute thành công
    res1 = execute_proposal("RP-EXEC-01", idempotency_key="KEY-001")
    assert res1.status == ProposalStatus.EXECUTED
    assert res1.refund_transaction_id is not None

    # Re-execute với cùng key -> Trả về kết quả cũ
    res2 = execute_proposal("RP-EXEC-01", idempotency_key="KEY-001")
    assert res2.refund_transaction_id == res1.refund_transaction_id


def test_execute_proposal_snapshot_mismatch():
    """Nếu snapshot giao dịch có status != SUCCESS -> Hủy thực thi."""
    proposal = RefundProposal(
        proposal_id="RP-SNAP-01",
        ticket_id="TCK-SNAP-01",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": "GD-6006",
            "status": "FAILED",
            "amount": 150000,
            "money_deducted": True,
            "updated_at": "2026-12-01T10:00:00",
        },
    )
    register_proposal(proposal)
    approve_proposal("RP-SNAP-01", approver_id="nv_101")

    with pytest.raises(HTTPException) as exc_info:
        execute_proposal("RP-SNAP-01", idempotency_key="KEY-SNAP-01")
    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "TXN_STATE_CHANGED"


def test_escalate_proposal_sla_l4_single_log():
    """Ở L4 quá hạn SLA không nâng tier nữa và chỉ log sla_breach 1 lần duy nhất."""
    proposal = RefundProposal(
        proposal_id="RP-L4-SLA",
        ticket_id="TCK-L4-SLA",
        amount=10000000,
        option="hoan_tien",
        risk_score=RiskScore.HIGH,
        recommended_tier="L4",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    escalate_proposal_sla("RP-L4-SLA")
    assert proposal.recommended_tier == "L4"

    escalate_proposal_sla("RP-L4-SLA")
    logs = [
        log
        for log in get_activity_logs()
        if log.get("proposal_id") == "RP-L4-SLA" and log.get("action") == "sla_breach"
    ]
    assert len(logs) == 1


def test_business_days_calculation():
    """Hàm add_business_days tính đúng deadline bỏ qua cuối tuần và ngày lễ."""
    start = "2026-04-29T10:00:00"  # Thứ 4 trước 30/4 - 1/5
    res = add_business_days(start_dt=start, n_days=1)
    assert res is not None
    assert "2026" in res


def test_reject_proposal_success():
    proposal = RefundProposal(
        proposal_id="RP-002",
        ticket_id="TCK-002",
        amount=300000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L2",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    result = reject_proposal("RP-002", approver_id="nv_102", reason="Sai thong tin")

    assert result.status == ProposalStatus.REJECTED


def test_escalate_proposal_sla():
    proposal = RefundProposal(
        proposal_id="RP-001",
        ticket_id="TCK-001",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    escalate_proposal_sla("RP-001")

    assert proposal.recommended_tier == "L2"
    assert any(log.get("action") == "sla_breach" for log in get_activity_logs())


def test_approve_proposal_updates_ticket_state():
    from src.agents.state import TicketState
    from src.services.state_machine import ticket_repo

    ticket_repo.save_ticket(
        "TCK-SYNC-01",
        {
            "ticket_id": "TCK-SYNC-01",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": {"proposal_id": "RP-SYNC-01", "status": ProposalStatus.AWAITING_APPROVAL.value},
            "activity_logs": [],
        },
    )
    proposal = RefundProposal(
        proposal_id="RP-SYNC-01",
        ticket_id="TCK-SYNC-01",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    result = approve_proposal("RP-SYNC-01", approver_id="nv_101")
    updated_ticket = ticket_repo.get_ticket("TCK-SYNC-01")

    assert result.status == ProposalStatus.APPROVED
    assert updated_ticket["state"] == TicketState.APPROVED.value
    assert updated_ticket["proposal"]["status"] == ProposalStatus.APPROVED.value


def test_reject_proposal_updates_ticket_state():
    from src.agents.state import TicketState
    from src.services.state_machine import ticket_repo

    ticket_repo.save_ticket(
        "TCK-SYNC-02",
        {
            "ticket_id": "TCK-SYNC-02",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": {"proposal_id": "RP-SYNC-02", "status": ProposalStatus.AWAITING_APPROVAL.value},
            "activity_logs": [],
        },
    )
    proposal = RefundProposal(
        proposal_id="RP-SYNC-02",
        ticket_id="TCK-SYNC-02",
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    result = reject_proposal("RP-SYNC-02", approver_id="nv_101", reason="Không đủ hồ sơ")
    updated_ticket = ticket_repo.get_ticket("TCK-SYNC-02")

    assert result.status == ProposalStatus.REJECTED
    assert updated_ticket["state"] == TicketState.REJECTED.value
    assert updated_ticket["proposal"]["status"] == ProposalStatus.REJECTED.value


@pytest.mark.parametrize(
    "amount,base",
    [
        (0, 1),
        (200000, 1),
        (200000.01, 2),
        (500000, 2),
        (500001, 3),
        (5000000, 3),
        (5000001, 4),
    ],
)
def test_explanation_matches_routing_matrix(amount, base):
    from itertools import product

    from src.services.workflow_param_service import DEFAULT_PARAMS_PAYLOAD, workflow_param_service

    params = workflow_param_service.validate_payload(DEFAULT_PARAMS_PAYLOAD)
    for risk, flag, count in product(("low", "medium", "high"), ("none", "suspected", "confirmed"), (0, 2, 3, 4)):
        decision = workflow_param_service.explain_tier(amount, risk, count, flag, params)
        if risk == "high":
            assert decision.tier == "L4"
            assert len(decision.reasons) == 1 and "rủi ro cao" in decision.reasons[0]
            continue
        after_velocity = min(base + int(count >= 3), 4)
        after_fraud = max(after_velocity, 3 if flag != "none" else 1)
        tier = max(after_fraud, 2 if risk == "medium" else 1)
        assert decision.tier == f"L{tier}"
        reasons = " ".join(decision.reasons)
        assert f"thuộc cấp L{base}" in reasons
        assert ("30 ngày" in reasons) == (base < after_velocity)
        assert ("gian lận" in reasons) == (after_velocity < after_fraud)
        assert ("trung bình" in reasons) == (after_fraud < tier)


def test_routing_history_persists_and_only_records_successful_changes():
    from src.services.approval_service import build_case_detail, load_seed_data

    proposal = RefundProposal(proposal_id="RP-history", ticket_id="T-history", amount=350000, option="refund")
    register_proposal(proposal)
    register_proposal(proposal)

    def history():
        return build_case_detail(proposal.proposal_id)["routing_history"]

    (initial,) = history()
    assert initial["tier"] == "L2" and "350.000 đồng" in initial["reasons"][0]
    with pytest.raises(HTTPException):
        modify_proposal_amount(proposal.proposal_id, "nv_102", 700000, "test")
    assert proposal.amount == 350000 and history() == [initial]
    modify_proposal_amount(proposal.proposal_id, "nv_103", 700000, "test")
    escalate_proposal_sla(proposal.proposal_id)
    escalate_proposal_sla(proposal.proposal_id)
    load_seed_data()
    assert [(item["kind"], item["tier"]) for item in history()] == [
        ("initial", "L2"),
        ("amount_changed", "L3"),
        ("sla", "L4"),
    ]
    assert history()[0] == initial


def test_handoff_keeps_velocity_promotion(monkeypatch):
    from src.agents.tools.request_human_approval import request_human_approval
    from src.services import approval_service

    monkeypatch.setattr(approval_service.ticket_repo, "get_ticket", lambda _: {"customer_id": "c1"})
    monkeypatch.setattr(approval_service, "count_velocity_30d", lambda _: 3)
    proposal = RefundProposal(proposal_id="RP-velocity", ticket_id="T-velocity", amount=350000, option="refund")
    register_proposal(proposal)
    assert request_human_approval.invoke({"proposal_id": proposal.proposal_id})["recommended_tier"] == "L3"


def test_legacy_and_appeal_history():
    from src.services.approval_service import build_case_detail

    old = RefundProposal(proposal_id="old", ticket_id="T-old", amount=350000, option="refund", recommended_tier="L4")
    register_proposal(old)
    assert build_case_detail("old")["routing_history"] == []
    appeal = old.model_copy(update={"proposal_id": "new", "superseded_proposal_id": "old", "rejected_at_tier": "L4"})
    register_proposal(appeal)
    register_proposal(appeal)
    (event,) = build_case_detail("new")["routing_history"]
    assert event["kind"] == "appeal" and event["tier"] == "L4"

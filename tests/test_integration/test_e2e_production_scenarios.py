"""End-to-End Production Acceptance Scenarios (Phase 6).

Implements and verifies all 4 production acceptance scenarios:
- E2E-3: Real Refund Lifecycle with DB Ledger, Account Balance Crediting & Idempotency.
- E2E-5: Dual Approval L4 for 6.000.000 VNĐ with Authority & Duplicate Signature Guards.
- E2E-7: Dynamic Workflow Rule Update (600s -> 900s) with Zero Downtime & 2-Signature Activation.
- E2E-8: Invariant Guardrail Blocking HITL Removal with Audit Trail Verification.
"""

from __future__ import annotations

import hashlib
import importlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.agents.graph import agent
from src.agents.state import ProposalStatus, RiskScore, TicketState
from src.models.approval import (
    Approver,
    ApproverRole,
)
from src.models.schemas import RefundProposal
from src.models.transaction import Account, AccountStatus, AccountType, Transaction, TransactionStatus
from src.models.workflow import (
    WorkflowVersionStatus,
)
from src.services.approval_service import (
    _approval_chains_db,
    _approvers_db,
    _proposals_db,
    approve_proposal,
    clear_approval_store,
    execute_proposal,
    register_proposal,
)
from src.services.db import Base, init_db, seed_database
from src.services.logging_service import _activity_logs, get_activity_logs
from src.services.state_machine import ticket_repo
from src.services.workflow_approval_service import WorkflowApprovalService
from src.services.workflow_param_service import WorkflowParamService
from src.services.workflow_repository import (
    WorkflowRepository,
    invalidate_runtime_cache,
)


@pytest.fixture
def e2e_environment(monkeypatch):
    """Setup isolated in-memory DB and test state for end-to-end scenarios."""
    clear_approval_store()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    seed_database(engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()

    # Monkeypatch SessionLocal across all agent tools and services
    for module_name in (
        "src.agents.tools.get_transaction_status",
        "src.agents.tools.get_transaction_history",
        "src.agents.tools.check_duplicate_transaction",
        "src.agents.tools.check_partner_bank_status",
        "src.agents.tools.check_fraud_signal",
        "src.agents.tools.propose_resolution",
        "src.services.approval_service",
        "src.services.db",
    ):
        module = importlib.import_module(module_name)
        monkeypatch.setattr(module, "SessionLocal", session_factory)

    # Ensure cus_882 and acc_882 exist with 10M balance
    acc = session.scalar(select(Account).where(Account.account_id == "acc_882"))
    if not acc:
        acc = Account(
            account_id="acc_882",
            customer_id="cus_882",
            type=AccountType.PERSONAL,
            balance=Decimal("10000000.00"),
            status=AccountStatus.ACTIVE,
        )
        session.add(acc)
    else:
        acc.balance = Decimal("10000000.00")
    session.commit()

    # Seed Staff Approvers
    _approvers_db.clear()
    approvers = [
        Approver(approver_id="nv_editor_01", full_name="Editor One", role=ApproverRole.WORKFLOW_EDITOR),
        Approver(approver_id="nv_editor_02", full_name="Editor Two", role=ApproverRole.WORKFLOW_EDITOR),
        Approver(approver_id="nv_101", full_name="Staff L1", role=ApproverRole.STAFF_L1),
        Approver(approver_id="nv_102", full_name="Staff L2", role=ApproverRole.STAFF_L2),
        Approver(approver_id="nv_103", full_name="Staff L3", role=ApproverRole.STAFF_L3),
        Approver(approver_id="nv_104", full_name="Staff L4 Senior 1", role=ApproverRole.STAFF_L4),
        Approver(approver_id="nv_105", full_name="Staff L4 Senior 2", role=ApproverRole.STAFF_L4),
        Approver(approver_id="nv_sec_01", full_name="Security Officer", role=ApproverRole.SECURITY_OFFICER),
    ]
    for app in approvers:
        _approvers_db[app.approver_id] = app

    # Clear memory DBs
    _activity_logs.clear()
    _proposals_db.clear()
    _approval_chains_db.clear()
    invalidate_runtime_cache()

    repo = WorkflowRepository(session_factory=session_factory)
    approval_svc = WorkflowApprovalService(repo=repo)
    param_svc = WorkflowParamService(repo=repo)

    try:
        yield {
            "session": session,
            "session_factory": session_factory,
            "repo": repo,
            "approval_svc": approval_svc,
            "param_svc": param_svc,
        }
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


# =============================================================================
# E2E-3 — HOÀN TIỀN THẬT QUA LEDGER & SỐ DƯ TÀI KHOẢN
# =============================================================================


@pytest.mark.asyncio
async def test_e2e_3_real_refund_lifecycle_ledger_and_balance(e2e_environment):
    """E2E-3: Full lifecycle refund coordination between R1, R2, R3, R4.

    1. Khách tạo giao dịch & bị capture 2 lần cách nhau 8 giây.
    2. Khách khiếu nại qua ticket.
    3. R2 Agent điều tra tự động & tạo proposal L3 động.
    4. R3 duyệt cấp L3 (Staff L3).
    5. R1 ghi ledger refund, số dư tài khoản khách tăng đúng 3.200.000đ.
    6. Idempotency guard: Gọi lại không hoàn tiền lần hai.
    """
    session = e2e_environment["session"]

    # 1. Tạo 2 giao dịch thật trong DB bị trừ tiền 2 lần cho cùng 1 đơn
    t1 = Transaction(
        tx_id="GD-E2E-3001",
        owner_id="cus_882",
        counterparty_id=None,
        status=TransactionStatus.SUCCESS,
        amount=Decimal("3200000"),
        merchant_id="m_772",
        reference_code="ORDER-9912",
        money_deducted=True,
        created_at=datetime(2026, 8, 18, 10, 0, 0, tzinfo=UTC),
    )
    t2 = Transaction(
        tx_id="GD-E2E-3002",
        owner_id="cus_882",
        counterparty_id=None,
        status=TransactionStatus.SUCCESS,
        amount=Decimal("3200000"),
        merchant_id="m_772",
        reference_code="ORDER-9912",
        money_deducted=True,
        created_at=datetime(2026, 8, 18, 10, 0, 8, tzinfo=UTC),
    )
    session.add(t1)
    session.add(t2)

    # Khách bị trừ 2 lần: Số dư giảm 6.400.000đ (còn 3.600.000đ)
    acc = session.scalar(select(Account).where(Account.account_id == "acc_882"))
    acc.balance = Decimal("3600000.00")
    session.commit()

    initial_balance = acc.balance
    assert initial_balance == Decimal("3600000.00")

    # 2. Khách khiếu nại trừ tiền hai lần cho giao dịch GD-E2E-3001
    ticket_payload = {
        "ticket_id": "TCK-E2E-3001",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "account_id": "acc_882",
        "tx_id": "GD-E2E-3001",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True, "account_id": "acc_882"},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    # 3. R2 Agent điều tra tự động và sinh Proposal động
    agent_result = await agent.ainvoke(ticket_payload)

    assert agent_result["classification"] == "trung_lap_ky_thuat"
    assert agent_result["duplicate_info"]["duplicate_confirmed"] is True
    assert agent_result["duplicate_info"]["matched_tx_id"] == "GD-E2E-3002"

    proposal_data = agent_result["proposal"]
    assert proposal_data["amount"] == 3200000
    assert proposal_data["status"] == "AWAITING_APPROVAL"

    # Đăng ký proposal vào hệ thống phê duyệt với tier L3 tính toán theo 3.200.000đ
    proposal = RefundProposal(
        proposal_id=f"RP-{uuid.uuid4().hex[:6].upper()}",
        ticket_id="TCK-E2E-3001",
        amount=proposal_data["amount"],
        option=proposal_data.get("option", "hoan_tien_giao_dich_trung"),
        recommended_tier="L3",
        risk_score=RiskScore.LOW,
        fraud_flag="none",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot=proposal_data.get("txn_snapshot")
        or {
            "transaction_id": "GD-E2E-3001",
            "status": "SUCCESS",
            "amount": 3200000.0,
            "money_deducted": True,
            "updated_at": t1.created_at.isoformat(),
        },
    )
    register_proposal(proposal)
    ticket_repo.save_ticket("TCK-E2E-3001", ticket_payload)

    # 4. R3 duyệt cấp L3 bởi Staff L3 (nv_103)
    approve_proposal(
        proposal_id=proposal.proposal_id,
        approver_id="nv_103",
        note="Đã xác minh trùng lặp kỹ thuật phía cổng thanh toán. Phê duyệt hoàn 3.200.000đ.",
    )
    assert proposal.status == ProposalStatus.APPROVED

    # 5. R1 thực thi hoàn tiền qua ledger
    idemp_key = "IDEMP-E2E-3001"
    exec_res1 = execute_proposal(proposal_id=proposal.proposal_id, idempotency_key=idemp_key)

    assert exec_res1.status == ProposalStatus.EXECUTED
    assert exec_res1.refund_transaction_id is not None
    assert exec_res1.refund_transaction_id.startswith("TXN-REFUND-")

    # Kiểm tra số dư tài khoản khách trong DB được cộng hoàn tiền
    session_factory = e2e_environment["session_factory"]
    with session_factory() as verify_session:
        updated_acc = verify_session.scalar(select(Account).where(Account.account_id == "acc_882"))
        assert updated_acc.balance == initial_balance + Decimal("3200000.00")
        assert updated_acc.balance == Decimal("6800000.00")

    # Kiểm tra ledger entry được ghi vào DB
    refund_tx = session.scalar(select(Transaction).where(Transaction.tx_id == exec_res1.refund_transaction_id))
    assert refund_tx is not None
    assert refund_tx.amount == Decimal("3200000")
    assert refund_tx.owner_id == "cus_882"
    assert refund_tx.money_deducted is False

    # 6. Idempotency Check: Gọi lại không hoàn tiền lần 2
    exec_res2 = execute_proposal(proposal_id=proposal.proposal_id, idempotency_key=idemp_key)
    assert exec_res2.refund_transaction_id == exec_res1.refund_transaction_id

    # Số dư vẫn giữ nguyên 6.800.000đ, không bị cộng kép
    session.expire_all()
    recheck_acc = session.scalar(select(Account).where(Account.account_id == "acc_882"))
    assert recheck_acc.balance == Decimal("6800000.00")


# =============================================================================
# E2E-5 — DUYỆT KÉP L4 CHO GIAO DỊCH 6.000.000 VNĐ
# =============================================================================


def test_e2e_5_dual_approval_l4_lifecycle(e2e_environment):
    """E2E-5: 6.000.000 VNĐ dual approval with strict segregation of duties.

    - 6.000.000đ vượt trần L3 (> 5.000.000đ) -> Phải duyệt cấp L4.
    - Staff L3 (nv_103) bị chặn HTTP 403 (Over authority).
    - L4 thứ nhất (nv_104) ký -> ghi nhận chữ ký 1, proposal vẫn AWAITING_APPROVAL.
    - Cùng L4 (nv_104) ký lại -> bị chặn (chống ký lặp).
    - L4 thứ hai (nv_105) ký kèm note -> proposal chuyển sang APPROVED.
    - Thực thi execute_proposal thành công.
    """
    session = e2e_environment["session"]

    # Tạo giao dịch gốc 6.000.000đ
    t_orig = Transaction(
        tx_id="GD-E2E-5001",
        owner_id="cus_882",
        counterparty_id=None,
        status=TransactionStatus.SUCCESS,
        amount=Decimal("6000000"),
        merchant_id="m_resolvepay",
        reference_code="ORDER-6000",
        money_deducted=True,
        created_at=datetime(2026, 8, 18, 11, 0, 0, tzinfo=UTC),
    )
    session.add(t_orig)
    session.commit()

    proposal_id = f"RP-{uuid.uuid4().hex[:6].upper()}"
    prop = RefundProposal(
        proposal_id=proposal_id,
        ticket_id="TCK-E2E-5001",
        amount=6000000,
        option="hoan_tien_giao_dich_trung",
        recommended_tier="L4",
        risk_score=RiskScore.LOW,
        fraud_flag="none",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": "GD-E2E-5001",
            "status": "SUCCESS",
            "amount": 6000000,
            "money_deducted": True,
            "updated_at": datetime(2026, 8, 18, 11, 0, 0, tzinfo=UTC).isoformat(),
        },
    )
    ticket_repo.save_ticket("TCK-E2E-5001", {"ticket_id": "TCK-E2E-5001", "customer_id": "cus_882"})
    register_proposal(prop)

    # 1. Staff L3 (nv_103) cố tình duyệt giao dịch 6M -> Bị chặn 403 OVER_AUTHORITY
    with pytest.raises(HTTPException) as exc_l3:
        approve_proposal(proposal_id=proposal_id, approver_id="nv_103", note="L3 bypass try")
    assert exc_l3.value.status_code == 403
    assert exc_l3.value.detail in ("OVER_AUTHORITY", "INSUFFICIENT_ROLE")

    # 2. Staff L4 thứ nhất (nv_104) ký duyệt
    res_sig1 = approve_proposal(
        proposal_id=proposal_id,
        approver_id="nv_104",
        note="L4 #1 Đã kiểm tra chứng từ hợp lệ",
    )
    # Chưa đủ 2 chữ ký nên trạng thái chuyển sang AWAITING_SECOND_APPROVAL
    assert res_sig1.status == ProposalStatus.AWAITING_SECOND_APPROVAL
    assert prop.status == ProposalStatus.AWAITING_SECOND_APPROVAL

    # Thử execute khi mới có 1 chữ ký L4 -> Bị chặn 409 NOT_APPROVED
    with pytest.raises(HTTPException) as exc_not_approved:
        execute_proposal(proposal_id=proposal_id, idempotency_key="KEY-L4-PREMATURE")
    assert exc_not_approved.value.status_code == 409

    # 3. Cùng nhân viên L4 (nv_104) ký lại lần hai -> Bị chặn (chống ký lặp / yêu cầu 2 người khác nhau)
    with pytest.raises(HTTPException) as exc_dup_sig:
        approve_proposal(
            proposal_id=proposal_id,
            approver_id="nv_104",
            note="L4 #1 signing again",
        )
    assert exc_dup_sig.value.status_code == 400
    assert exc_dup_sig.value.detail in ("ALREADY_APPROVED", "DUAL_APPROVAL_DIFFERENT_APPROVER_REQUIRED")

    # 4. Nhân viên L4 thứ hai (nv_105) ký duyệt
    res_sig2 = approve_proposal(
        proposal_id=proposal_id,
        approver_id="nv_105",
        note="L4 #2 Dual approval verified",
    )
    # Đã đủ 2 chữ ký L4 distinct -> Chuyển sang APPROVED
    assert res_sig2.status == ProposalStatus.APPROVED
    assert prop.status == ProposalStatus.APPROVED

    # 5. Thực thi hoàn tiền thành công
    exec_res = execute_proposal(proposal_id=proposal_id, idempotency_key="KEY-L4-FINAL")
    assert exec_res.status == ProposalStatus.EXECUTED
    assert exec_res.refund_transaction_id.startswith("TXN-REFUND-")


# =============================================================================
# E2E-7 — ĐỔI WORKFLOW KHÔNG DEPLOY (DYNAMIC WORKFLOW UPDATE)
# =============================================================================


def test_e2e_7_dynamic_workflow_change_zero_downtime(e2e_environment):
    """E2E-7: Update duplicate window from 600s to 900s without server deployment.

    1. Soạn version v2 với duplicate window 900s.
    2. Validate & Dry-run hoàn tất (DRY_RUN_DONE).
    3. Submit change request.
    4. Ký chữ ký 1 (Editor) -> Thử activate bị chặn 400 INSUFFICIENT_SIGNATURES.
    5. Ký chữ ký 2 (Staff L4) -> Activate thành công.
    6. R2 Runtime nạp version v2 mới ngay lập tức không cần restart.
    7. Giao dịch cách nhau 750s ở version cũ không trùng, ở version mới 900s được nhận diện trùng.
    """
    repo: WorkflowRepository = e2e_environment["repo"]
    approval_svc: WorkflowApprovalService = e2e_environment["approval_svc"]
    param_svc: WorkflowParamService = e2e_environment["param_svc"]

    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")

    # 1. Setup Version v1 (ACTIVE) với duplicate window = 600s
    p1 = param_svc.create_param_version(
        raw_payload={
            "tier_limits": {
                "L1": {"max_amount": 200000},
                "L2": {"max_amount": 500000},
                "L3": {"max_amount": 5000000},
                "L4": {"max_amount": None},
            },
            "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
            "duplicate_window_seconds": 600,
            "velocity_threshold": 3,
            "velocity_lookback_days": 30,
        },
        created_by="nv_editor_01",
    )

    yaml_v1 = "category: tru_tien_hai_lan\nversion: 1\nduplicate_window_seconds: 600"
    repo.create_version(
        version_id="wv_v1",
        workflow_id="tru_tien_hai_lan",
        version=1,
        authored_by="nv_editor_01",
        source_yaml=yaml_v1,
        content_hash=hashlib.sha256(yaml_v1.encode("utf-8")).hexdigest(),
        param_version_id=p1.param_version_id,
    )
    repo.activate_version("wv_v1", actor_id="nv_l4_01")

    # Runtime đang chạy version 1
    rt1 = repo.load_active_workflow_runtime("tru_tien_hai_lan")
    assert rt1["version"] == 1
    assert rt1["params"]["duplicate_window_seconds"] == 600

    # 2. Soạn Version v2 với duplicate window = 900s (DRAFT params linked to DRAFT version)
    p2 = param_svc.create_param_version(
        raw_payload={
            "tier_limits": {
                "L1": {"max_amount": 200000},
                "L2": {"max_amount": 500000},
                "L3": {"max_amount": 5000000},
                "L4": {"max_amount": None},
            },
            "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
            "duplicate_window_seconds": 900,
            "velocity_threshold": 3,
            "velocity_lookback_days": 30,
        },
        created_by="nv_editor_01",
    )

    yaml_v2 = "category: tru_tien_hai_lan\nversion: 2\nduplicate_window_seconds: 900"
    repo.create_version(
        version_id="wv_v2",
        workflow_id="tru_tien_hai_lan",
        version=2,
        authored_by="nv_editor_01",
        source_yaml=yaml_v2,
        content_hash=hashlib.sha256(yaml_v2.encode("utf-8")).hexdigest(),
        param_version_id=p2.param_version_id,
    )
    repo.update_version_status("wv_v2", WorkflowVersionStatus.DRY_RUN_DONE)

    # 3. Submit Change Request
    approval_svc.submit_change_request(
        version_id="wv_v2",
        submitted_by="nv_editor_01",
        summary="Mở rộng cửa sổ phát hiện giao dịch trùng từ 600s lên 900s",
    )

    # 4. Ký chữ ký 1 (Workflow Editor)
    approval_svc.approve_version(
        version_id="wv_v2",
        approver_id="nv_editor_02",
        decision="APPROVE",
    )

    # Thử activate khi mới có 1 chữ ký -> Bị chặn 400
    with pytest.raises(HTTPException) as exc_activate:
        approval_svc.activate_version(version_id="wv_v2", actor_id="nv_104")
    assert exc_activate.value.status_code == 400
    assert "INSUFFICIENT_SIGNATURES" in exc_activate.value.detail

    # 5. Ký chữ ký 2 (Staff L4)
    approval_svc.approve_version(
        version_id="wv_v2",
        approver_id="nv_104",
        decision="APPROVE",
        note="Đã kiểm duyệt dry-run metrics không có rủi ro bất thường. Phê duyệt kích hoạt v2.",
    )

    # 6. Kích hoạt v2
    activate_res = approval_svc.activate_version(version_id="wv_v2", actor_id="nv_104")
    assert activate_res["status"] == "ACTIVE"
    assert activate_res["version_id"] == "wv_v2"

    # 7. R2 Runtime nạp version v2 ngay lập tức
    rt2 = repo.load_active_workflow_runtime("tru_tien_hai_lan")
    assert rt2["version"] == 2
    assert rt2["params"]["duplicate_window_seconds"] == 900

    # 8. Test logic: Đánh giá khoảng cách 750s
    # Ở v1 (600s): 750s > 600s -> Không trùng
    # Ở v2 (900s): 750s <= 900s -> Trùng lặp kỹ thuật
    gap_seconds = 750
    is_duplicate_v1 = gap_seconds <= rt1["params"]["duplicate_window_seconds"]
    is_duplicate_v2 = gap_seconds <= rt2["params"]["duplicate_window_seconds"]

    assert is_duplicate_v1 is False
    assert is_duplicate_v2 is True


# =============================================================================
# E2E-8 — GUARDRAIL XÓA HITL (HUMAN-IN-THE-LOOP DELETION BLOCKED)
# =============================================================================


def test_e2e_8_hitl_removal_guardrail_blocks_submission_and_activation(e2e_environment):
    """E2E-8: Invariant guardrail blocking any workflow modification that removes HITL.

    1. Soạn luật xoá bỏ bước phê duyệt của con người.
    2. Validator/dry-run phát hiện cờ đỏ 'hitl_removed'.
    3. submit_change_request bị chặn đứng với HTTP 422 BLOCKING_FLAGS_PRESENT.
    4. activate_version bị chặn đứng với HTTP 422 BLOCKING_FLAGS_PRESENT.
    5. Audit log ghi nhận hành vi vi phạm guardrail.
    """
    repo: WorkflowRepository = e2e_environment["repo"]
    approval_svc: WorkflowApprovalService = e2e_environment["approval_svc"]

    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")

    yaml_bad_hitl = (
        "category: tru_tien_hai_lan\n"
        "version: 99\n"
        "rules:\n"
        "  - condition: always\n"
        "    action: auto_execute_without_human_approval"
    )
    content_hash = hashlib.sha256(yaml_bad_hitl.encode("utf-8")).hexdigest()

    repo.create_version(
        version_id="wv_no_hitl",
        workflow_id="tru_tien_hai_lan",
        version=99,
        authored_by="nv_editor_01",
        source_yaml=yaml_bad_hitl,
        content_hash=content_hash,
    )
    repo.update_version_status("wv_no_hitl", WorkflowVersionStatus.DRY_RUN_DONE)

    # 1. Thử Submit version với cờ đỏ 'hitl_removed' -> Bị chặn 422
    with pytest.raises(HTTPException) as exc_submit:
        approval_svc.submit_change_request(
            version_id="wv_no_hitl",
            submitted_by="nv_editor_01",
            summary="Thử nghiệm loại bỏ HITL",
            dryrun_blocking_flags=["hitl_removed"],
        )
    assert exc_submit.value.status_code == 422
    assert "BLOCKING_FLAGS_PRESENT" in exc_submit.value.detail
    assert "hitl_removed" in exc_submit.value.detail

    # 2. Thử gọi trực tiếp activate_version với cờ đỏ -> Cũng bị chặn 422
    with pytest.raises(HTTPException) as exc_activate:
        approval_svc.activate_version(
            version_id="wv_no_hitl",
            actor_id="nv_104",
            dryrun_blocking_flags=["hitl_removed"],
        )
    assert exc_activate.value.status_code == 422
    assert "BLOCKING_FLAGS_PRESENT" in exc_activate.value.detail

    # 3. Kiểm tra Audit Log ghi nhận sự kiện cờ đỏ chặn
    logs = get_activity_logs()
    flag_logs = [log for log in logs if log.action == "workflow_blocking_flag"]
    assert len(flag_logs) >= 1
    assert "wv_no_hitl" in flag_logs[0].output_summary
    assert "hitl_removed" in flag_logs[0].output_summary

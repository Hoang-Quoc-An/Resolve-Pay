"""Integration & Contract Tests: Workflow Cross-Role Seams (Phase 5).

Verifies end-to-end integration contracts among:
- Role 3 (Workflow Engine & Approval)
- Role 2 (Rule Runtime Engine & Parameter Resolver)
- Role 4 (Audit Trail & Activity Logging)
- Role 1 (Settlement & Ledger / execute_refund)
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Generator

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.agents.state import RiskScore
from src.models.approval import (
    Approver,
    ApproverRole,
    ProposalStatus,
)
from src.models.schemas import RefundProposal
from src.models.workflow import (
    WorkflowParamStatus,
    WorkflowVersionStatus,
)
from src.services.approval_service import (
    _approval_chains_db,
    _approvers_db,
    _proposals_db,
    approve_proposal,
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
    WorkflowRepositoryError,
    invalidate_runtime_cache,
)


@pytest.fixture
def seam_db_session() -> Generator[Session, None, None]:
    """In-memory SQLite session with full table schema for integration tests."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    seed_database(engine)
    testing_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = testing_session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def seam_services(seam_db_session: Session, monkeypatch: pytest.MonkeyPatch) -> dict:
    """Fixture providing initialized services with in-memory SQLite repository."""
    repo = WorkflowRepository(session_factory=lambda: seam_db_session)
    approval_svc = WorkflowApprovalService(repo=repo)
    param_svc = WorkflowParamService(repo=repo)

    # Seed Approvers
    _approvers_db.clear()
    approvers = [
        Approver(approver_id="nv_editor_01", full_name="Editor One", role=ApproverRole.WORKFLOW_EDITOR),
        Approver(approver_id="nv_editor_02", full_name="Editor Two", role=ApproverRole.WORKFLOW_EDITOR),
        Approver(approver_id="nv_l3_01", full_name="Staff L3", role=ApproverRole.STAFF_L3),
        Approver(approver_id="nv_l4_01", full_name="Staff L4 Main", role=ApproverRole.STAFF_L4),
        Approver(approver_id="nv_sec_01", full_name="Security Officer", role=ApproverRole.SECURITY_OFFICER),
    ]
    for app in approvers:
        _approvers_db[app.approver_id] = app

    # Clear memory DBs and cache
    _activity_logs.clear()
    _proposals_db.clear()
    _approval_chains_db.clear()
    invalidate_runtime_cache()

    import src.services.approval_service as approval_service

    monkeypatch.setattr(approval_service, "SessionLocal", lambda: seam_db_session)

    return {
        "repo": repo,
        "approval_svc": approval_svc,
        "param_svc": param_svc,
        "session": seam_db_session,
    }


# =============================================================================
# 1. SEAM VỚI ROLE 2 (Rule Runtime Engine)
# =============================================================================


def test_seam_r2_load_active_workflow_runtime(seam_services):
    """T-SEAM-01: R2 Runtime loads the verified ACTIVE workflow version and its parameters."""
    repo: WorkflowRepository = seam_services["repo"]

    # 1. Setup definition and active version
    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")
    repo.create_param(
        param_version_id="pv_101",
        version=1,
        payload={"tier_limits": {"L1": {"max_amount": 200000}}},
        created_by="nv_editor_01",
        status=WorkflowParamStatus.ACTIVE,
    )

    source_yaml = "category: tru_tien_hai_lan\nversion: 1\nrules: []"
    content_hash = hashlib.sha256(source_yaml.encode("utf-8")).hexdigest()

    repo.create_version(
        version_id="wv_01",
        workflow_id="tru_tien_hai_lan",
        version=1,
        authored_by="nv_editor_01",
        source_yaml=source_yaml,
        content_hash=content_hash,
        param_version_id="pv_101",
    )
    repo.update_version_status("wv_01", WorkflowVersionStatus.ACTIVE)

    # 2. Runtime loads active workflow
    runtime = repo.load_active_workflow_runtime("tru_tien_hai_lan")

    assert runtime["workflow_version_id"] == "wv_01"
    assert runtime["workflow_id"] == "tru_tien_hai_lan"
    assert runtime["content_hash"] == content_hash
    assert runtime["param_version_id"] == "pv_101"
    assert runtime["params"]["tier_limits"]["L1"]["max_amount"] == 200000


def test_seam_r2_cryptographic_integrity_guard(seam_services):
    """T-SEAM-02: R2 Runtime blocks execution if content_hash is tampered or corrupted."""
    repo: WorkflowRepository = seam_services["repo"]

    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")
    source_yaml = "category: tru_tien_hai_lan\nversion: 1"

    # Lưu content_hash sai (giả lập dữ liệu trong DB bị can thiệp bất hợp pháp)
    repo.create_version(
        version_id="wv_corrupt",
        workflow_id="tru_tien_hai_lan",
        version=1,
        authored_by="nv_editor_01",
        source_yaml=source_yaml,
        content_hash="tampered_hash_1234567890",
    )
    repo.update_version_status("wv_corrupt", WorkflowVersionStatus.ACTIVE)

    # R2 runtime phải ném lỗi toàn vẹn và từ chối chạy
    with pytest.raises(WorkflowRepositoryError) as exc_info:
        repo.load_active_workflow_runtime("tru_tien_hai_lan")

    assert "RUNTIME_INTEGRITY_MISMATCH" in str(exc_info.value)


def test_seam_r2_cache_invalidation_on_activation_and_rollback(seam_services):
    """T-SEAM-03: Cache is immediately invalidated upon version activation and break-glass rollback."""
    repo: WorkflowRepository = seam_services["repo"]
    approval_svc: WorkflowApprovalService = seam_services["approval_svc"]

    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")

    # Tạo Version 1 (ACTIVE)
    yaml_1 = "category: tru_tien_hai_lan\nversion: 1"
    repo.create_version(
        version_id="wv_01",
        workflow_id="tru_tien_hai_lan",
        version=1,
        authored_by="nv_editor_01",
        source_yaml=yaml_1,
        content_hash=hashlib.sha256(yaml_1.encode("utf-8")).hexdigest(),
    )
    repo.update_version_status("wv_01", WorkflowVersionStatus.ACTIVE)

    # Nạp runtime ban đầu (sẽ được đưa vào in-memory cache)
    rt1 = repo.load_active_workflow_runtime("tru_tien_hai_lan")
    assert rt1["workflow_version_id"] == "wv_01"

    # Tạo Version 2 (AWAITING_SIGNATURES -> ký 2 chữ ký -> activate)
    yaml_2 = "category: tru_tien_hai_lan\nversion: 2"
    repo.create_version(
        version_id="wv_02",
        workflow_id="tru_tien_hai_lan",
        version=2,
        authored_by="nv_editor_01",
        source_yaml=yaml_2,
        content_hash=hashlib.sha256(yaml_2.encode("utf-8")).hexdigest(),
    )
    repo.update_version_status("wv_02", WorkflowVersionStatus.DRY_RUN_DONE)
    approval_svc.submit_change_request("wv_02", submitted_by="nv_editor_01", summary="v2 upgrade")
    approval_svc.approve_version("wv_02", approver_id="nv_editor_02", decision="APPROVE")
    approval_svc.approve_version("wv_02", approver_id="nv_l4_01", decision="APPROVE", note="L4 OK")

    # Kích hoạt v2 -> Cache phải được tự động làm mới
    approval_svc.activate_version("wv_02", actor_id="nv_l4_01")

    rt2 = repo.load_active_workflow_runtime("tru_tien_hai_lan")
    assert rt2["workflow_version_id"] == "wv_02"
    assert rt2["version"] == 2

    # Break-glass Rollback về v1 -> Cache tiếp tục được làm mới về v1
    approval_svc.rollback_version("wv_01", actor_id="nv_l4_01", note="Revert due to incident")

    rt_reverted = repo.load_active_workflow_runtime("tru_tien_hai_lan")
    assert rt_reverted["workflow_version_id"] == "wv_01"
    assert rt_reverted["version"] == 1


def test_seam_r2_dynamic_tier_routing_under_active_params(seam_services):
    """T-SEAM-04: Tickets evaluate under updated parameters (L1 cap raised from 200k to 300k)."""
    repo: WorkflowRepository = seam_services["repo"]
    param_svc: WorkflowParamService = seam_services["param_svc"]

    # 1. Ban đầu: Hạn mức mặc định L1 = 200.000 VNĐ
    initial_tier = param_svc.route_tier_dynamic(amount=250000, risk_score="low")
    assert initial_tier == "L2"  # 250k vượt quá 200k -> lên L2

    # 2. Tạo và kích hoạt bản ghi tham số mới qua WorkflowVersion: L1 = 300.000, L2 = 800.000
    new_param = param_svc.create_param_version(
        raw_payload={
            "tier_limits": {
                "L1": {"max_amount": 300000},
                "L2": {"max_amount": 800000},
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
    repo.create_version(
        version_id="wv_seam_param_01",
        workflow_id="tru_tien_hai_lan",
        version=99,
        authored_by="nv_editor_01",
        source_yaml="category: tru_tien_hai_lan\nversion: 99",
        content_hash="mock_hash",
        param_version_id=new_param.param_version_id,
    )
    repo.activate_version("wv_seam_param_01", actor_id="nv_l4_01")

    # 3. Đánh giá lại giao dịch 250k sau khi kích hoạt tham số mới -> Thuộc L1
    updated_tier = param_svc.route_tier_dynamic(amount=250000, risk_score="low")
    assert updated_tier == "L1"


# =============================================================================
# 2. SEAM VỚI ROLE 4 (Audit Trail & Activity Logging)
# =============================================================================


def test_seam_r4_audit_trail_captures_complete_workflow_lifecycle(seam_services):
    """T-SEAM-05: Audit trail records submit, approve, activate, rollback, blocking flags, and params."""
    repo: WorkflowRepository = seam_services["repo"]
    approval_svc: WorkflowApprovalService = seam_services["approval_svc"]
    param_svc: WorkflowParamService = seam_services["param_svc"]

    repo.create_definition(workflow_id="tru_tien_hai_lan", category="tru_tien_hai_lan")

    # 1. Thử submit với cờ đỏ -> Bị chặn và ghi nhận audit log
    yaml_bad = "category: tru_tien_hai_lan\nversion: 1"
    repo.create_version(
        version_id="wv_red_flag",
        workflow_id="tru_tien_hai_lan",
        version=1,
        authored_by="nv_editor_01",
        source_yaml=yaml_bad,
        content_hash=hashlib.sha256(yaml_bad.encode("utf-8")).hexdigest(),
    )
    repo.update_version_status("wv_red_flag", WorkflowVersionStatus.DRY_RUN_DONE)

    with pytest.raises(HTTPException):
        approval_svc.submit_change_request(
            "wv_red_flag",
            submitted_by="nv_editor_01",
            summary="Bad version",
            dryrun_blocking_flags=["hitl_removed"],
        )

    # 2. Tạo bản ghi tham số mới (DRAFT)
    pv = param_svc.create_param_version(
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

    # 3. Tạo bản workflow hợp lệ gắn param và đi hết vòng đời 2 chữ ký
    yaml_good = "category: tru_tien_hai_lan\nversion: 2"
    repo.create_version(
        version_id="wv_clean",
        workflow_id="tru_tien_hai_lan",
        version=2,
        authored_by="nv_editor_01",
        source_yaml=yaml_good,
        content_hash=hashlib.sha256(yaml_good.encode("utf-8")).hexdigest(),
        param_version_id=pv.param_version_id,
    )
    repo.update_version_status("wv_clean", WorkflowVersionStatus.DRY_RUN_DONE)

    # Submit
    approval_svc.submit_change_request("wv_clean", submitted_by="nv_editor_01", summary="Clean v2")

    # Approve (Editor)
    approval_svc.approve_version("wv_clean", approver_id="nv_editor_02", decision="APPROVE")

    # Approve (L4)
    approval_svc.approve_version("wv_clean", approver_id="nv_l4_01", decision="APPROVE", note="Audited OK")

    # Activate
    approval_svc.activate_version("wv_clean", actor_id="nv_l4_01")

    # Rollback (break-glass)
    approval_svc.rollback_version("wv_clean", actor_id="nv_sec_01", note="Security break-glass check")

    # 4. Kiểm tra toàn bộ chuỗi Audit Logs
    logs = get_activity_logs()
    actions = [log.action for log in logs]

    assert "workflow_blocking_flag" in actions
    assert "workflow_submitted" in actions
    assert "workflow_approved" in actions
    assert "workflow_activated" in actions
    assert "workflow_rollback" in actions
    assert "param_version_created" in actions
    assert "param_version_activated" in actions

    # Kiểm tra tính toàn vẹn của log entry (actor, action, input_hash)
    submit_log = next(log for log in logs if log.action == "workflow_submitted")
    assert submit_log.actor == "nv_editor_01"
    assert submit_log.input_hash is not None


# =============================================================================
# 3. SEAM VỚI ROLE 1 (Settlement & Ledger / execute_refund)
# =============================================================================


def test_seam_r1_refund_execution_blocks_unapproved_proposals(seam_services):
    """T-SEAM-06: execute_refund strictly blocks unapproved proposals (409 NOT_APPROVED)."""
    # 1. Tạo proposal ở trạng thái AWAITING_APPROVAL
    proposal_id = f"RP-{uuid.uuid4().hex[:6].upper()}"
    prop = RefundProposal(
        proposal_id=proposal_id,
        ticket_id="TCK-SEAM-001",
        amount=150000,
        option="hoan_tien_giao_dich_trung",
        recommended_tier="L1",
        risk_score=RiskScore.LOW,
        fraud_flag="none",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": "GD-6006",
            "status": "SUCCESS",
            "amount": 150000,
            "money_deducted": True,
            "updated_at": "2026-12-01T10:00:00",
        },
    )
    ticket_repo.save_ticket("TCK-SEAM-001", {"ticket_id": "TCK-SEAM-001", "customer_id": "cus_882"})
    register_proposal(prop)

    # 2. Thử thực thi hoàn tiền khi chưa duyệt -> Phải bị từ chối 409 NOT_APPROVED
    with pytest.raises(HTTPException) as exc_info:
        execute_proposal(proposal_id=proposal_id, idempotency_key="idemp_key_001")

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "NOT_APPROVED"


def test_seam_r1_refund_execution_idempotency_and_ledger_contract(seam_services):
    """T-SEAM-07: Approved refund executes cleanly, writes ledger, and remains idempotent."""
    proposal_id = f"RP-{uuid.uuid4().hex[:6].upper()}"
    prop = RefundProposal(
        proposal_id=proposal_id,
        ticket_id="TCK-SEAM-002",
        amount=150000,
        option="hoan_tien_giao_dich_trung",
        recommended_tier="L1",
        risk_score=RiskScore.LOW,
        fraud_flag="none",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": "GD-6006",
            "status": "SUCCESS",
            "amount": 150000,
            "money_deducted": True,
            "updated_at": "2026-12-01T10:00:00",
        },
    )
    ticket_repo.save_ticket("TCK-SEAM-002", {"ticket_id": "TCK-SEAM-002", "customer_id": "cus_882"})
    register_proposal(prop)

    # Phê duyệt proposal bằng vai duyệt tiền thật. `nv_editor_01` là
    # `workflow_editor` — vai soạn quy trình, không nằm trên trục quyền duyệt
    # tiền (ADR-006). Trước đây nó duyệt được hồ sơ L3 vì bị nhét vào
    # `ROLE_LEVELS` với level 3; đó chính là lỗi im lặng mà ADR-006 chặn.
    approve_proposal(
        proposal_id=proposal_id,
        approver_id="nv_l3_01",
        note="Approved for seam testing",
    )

    assert prop.status == ProposalStatus.APPROVED

    idemp_key = f"idemp_{uuid.uuid4().hex[:8]}"

    # Lần 1: Thực thi thành công
    res1 = execute_proposal(proposal_id=proposal_id, idempotency_key=idemp_key)
    assert res1.status == ProposalStatus.EXECUTED
    assert res1.refund_transaction_id.startswith("TXN-REFUND-")

    # Lần 2: Gọi lại cùng idempotency key -> Phải trả về cùng giao dịch hoàn tiền mà không sinh duplicate
    res2 = execute_proposal(proposal_id=proposal_id, idempotency_key=idemp_key)
    assert res2.refund_transaction_id == res1.refund_transaction_id
    assert res2.status == ProposalStatus.EXECUTED

    # Kiểm tra log activity ghi nhận audit execute_refund
    logs = get_activity_logs()
    refund_logs = [log for log in logs if log.action == "execute_refund"]
    assert len(refund_logs) >= 1
    assert refund_logs[0].ticket_id == "TCK-SEAM-002"

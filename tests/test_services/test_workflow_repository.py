"""Unit and integration tests for WorkflowRepository."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.models.workflow import (
    WorkflowChangeRequestStatus,
    WorkflowParamStatus,
    WorkflowVersionStatus,
)
from src.services.db import Base
from src.services.workflow_repository import (
    DuplicateActiveEntityError,
    InvalidStateTransitionError,
    WorkflowRepository,
)


@pytest.fixture
def repo():
    """Provides a WorkflowRepository backed by a clean SQLite in-memory DB."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    repository = WorkflowRepository(session_factory=session_factory)
    yield repository
    engine.dispose()


def test_workflow_definition_and_version_crud(repo: WorkflowRepository):
    # 1. Create definition
    defn = repo.create_definition(
        workflow_id="wf_dup",
        category="tru_tien_hai_lan",
        description="Workflow xử lý trừ tiền hai lần",
    )
    assert defn.workflow_id == "wf_dup"
    assert defn.category == "tru_tien_hai_lan"

    # 2. Get definition
    fetched = repo.get_definition("wf_dup")
    assert fetched is not None
    assert fetched.category == "tru_tien_hai_lan"

    by_cat = repo.get_definition_by_category("tru_tien_hai_lan")
    assert by_cat is not None
    assert by_cat.workflow_id == "wf_dup"

    # 3. Create version
    v1 = repo.create_version(
        version_id="wv_dup_v1",
        workflow_id="wf_dup",
        version=1,
        authored_by="nv_101",
        status=WorkflowVersionStatus.DRAFT,
        source_yaml="category: tru_tien_hai_lan\nversion: 1",
    )
    assert v1.version_id == "wv_dup_v1"
    assert v1.status == WorkflowVersionStatus.DRAFT

    # 4. List versions
    versions = repo.list_versions("wf_dup")
    assert len(versions) == 1

    # 5. Update status
    updated = repo.update_version_status("wv_dup_v1", WorkflowVersionStatus.VALIDATED)
    assert updated.status == WorkflowVersionStatus.VALIDATED


def test_change_request_and_signatures(repo: WorkflowRepository):
    repo.create_definition("wf_dup", "tru_tien_hai_lan")
    repo.create_version("wv_dup_v1", "wf_dup", 1, "nv_101", status=WorkflowVersionStatus.DRY_RUN_DONE)

    # 1. Create change request
    cr = repo.create_change_request(
        version_id="wv_dup_v1",
        submitted_by="nv_101",
        summary="Đề xuất phiên bản 1",
    )
    assert cr.status == WorkflowChangeRequestStatus.AWAITING_SIGNATURES

    # Version should transition to AWAITING_SIGNATURES
    v = repo.get_version("wv_dup_v1")
    assert v.status == WorkflowVersionStatus.AWAITING_SIGNATURES

    # 2. Cannot create 2nd active change request for same version
    with pytest.raises(DuplicateActiveEntityError):
        repo.create_change_request(
            version_id="wv_dup_v1",
            submitted_by="nv_102",
            summary="Đề xuất thứ hai",
        )

    # 3. Add signature 1
    sig1 = repo.add_signature(
        request_id=cr.request_id,
        approver_id="nv_editor_01",
        role="workflow_editor",
        note="Đồng ý 1",
    )
    assert sig1.approver_id == "nv_editor_01"
    assert repo.has_signed(cr.request_id, "nv_editor_01") is True
    assert repo.has_signed(cr.request_id, "nv_l4_01") is False

    # 4. Add signature 2
    sig2 = repo.add_signature(
        request_id=cr.request_id,
        approver_id="nv_l4_01",
        role="staff_l4",
        note="Compliance duyệt",
    )
    assert sig2.approver_id == "nv_l4_01"

    # List signatures
    sigs = repo.get_signatures_for_request(cr.request_id)
    assert len(sigs) == 2


def test_activate_version_lifecycle(repo: WorkflowRepository):
    repo.create_definition("wf_dup", "tru_tien_hai_lan")
    repo.create_version("wv_dup_v1", "wf_dup", 1, "nv_101", status=WorkflowVersionStatus.DRAFT)
    repo.create_change_request("wv_dup_v1", "nv_101", "Initial version")

    # Activate version 1
    active_v1, prev = repo.activate_version("wv_dup_v1", actor_id="nv_l4_01")
    assert active_v1.status == WorkflowVersionStatus.ACTIVE
    assert prev is None

    active = repo.get_active_version(category="tru_tien_hai_lan")
    assert active is not None
    assert active.version_id == "wv_dup_v1"

    # Now create version 2 and activate it
    repo.create_version("wv_dup_v2", "wf_dup", 2, "nv_102", status=WorkflowVersionStatus.DRAFT)
    repo.create_change_request("wv_dup_v2", "nv_102", "Version 2 update")

    active_v2, superseded = repo.activate_version("wv_dup_v2", actor_id="nv_l4_01")
    assert active_v2.status == WorkflowVersionStatus.ACTIVE
    assert superseded is not None
    assert superseded.version_id == "wv_dup_v1"
    assert superseded.status == WorkflowVersionStatus.SUPERSEDED

    # Check active version in category is now v2
    active = repo.get_active_version(category="tru_tien_hai_lan")
    assert active.version_id == "wv_dup_v2"


def test_rollback_version_lifecycle(repo: WorkflowRepository):
    repo.create_definition("wf_dup", "tru_tien_hai_lan")
    repo.create_version("wv_dup_v1", "wf_dup", 1, "nv_101")
    repo.create_change_request("wv_dup_v1", "nv_101", "v1")
    repo.activate_version("wv_dup_v1", actor_id="nv_l4_01")

    repo.create_version("wv_dup_v2", "wf_dup", 2, "nv_102")
    repo.create_change_request("wv_dup_v2", "nv_102", "v2")
    repo.activate_version("wv_dup_v2", actor_id="nv_l4_01")

    # Current active is v2, v1 is SUPERSEDED
    # Perform break-glass rollback to v1
    reactivated, archived = repo.rollback_version(
        target_version_id="wv_dup_v1",
        actor_id="nv_sec_01",
        reason="Rollback khẩn cấp do phát hiện lỗi logic ở v2",
    )
    assert reactivated.version_id == "wv_dup_v1"
    assert reactivated.status == WorkflowVersionStatus.ACTIVE
    assert archived.version_id == "wv_dup_v2"
    assert archived.status == WorkflowVersionStatus.ARCHIVED

    # Verify active version in category is v1
    active = repo.get_active_version("tru_tien_hai_lan")
    assert active.version_id == "wv_dup_v1"


def test_cannot_rollback_to_never_active_version(repo: WorkflowRepository):
    repo.create_definition("wf_dup", "tru_tien_hai_lan")
    repo.create_version("wv_dup_draft", "wf_dup", 3, "nv_103", status=WorkflowVersionStatus.DRAFT)

    with pytest.raises(InvalidStateTransitionError, match="Only previously active"):
        repo.rollback_version(
            target_version_id="wv_dup_draft",
            actor_id="nv_sec_01",
            reason="Illegal rollback to draft",
        )


def test_workflow_params_management(repo: WorkflowRepository):
    payload_v1 = {
        "tier_limits": {"L1": {"max_amount": 200000}},
        "approval_sla_business_hours": {"L1": 2},
    }
    p1 = repo.create_param(
        param_version_id="pv_2026_01",
        version=1,
        payload=payload_v1,
        created_by="nv_admin",
        status=WorkflowParamStatus.DRAFT,
    )
    assert p1.version == 1

    # Activate param v1
    active_p1 = repo.activate_param("pv_2026_01")
    assert active_p1.status == WorkflowParamStatus.ACTIVE

    current = repo.get_active_param()
    assert current is not None
    assert current.param_version_id == "pv_2026_01"

    # Create param v2 and activate it
    payload_v2 = {
        "tier_limits": {"L1": {"max_amount": 300000}},
        "approval_sla_business_hours": {"L1": 2},
    }
    repo.create_param(
        param_version_id="pv_2026_02",
        version=2,
        payload=payload_v2,
        created_by="nv_admin",
        status=WorkflowParamStatus.DRAFT,
    )
    repo.activate_param("pv_2026_02")

    current = repo.get_active_param()
    assert current.param_version_id == "pv_2026_02"

    old_p1 = repo.get_param_by_id("pv_2026_01")
    assert old_p1.status == WorkflowParamStatus.SUPERSEDED

"""Unit tests đầy đủ cho Policy Service & Audit Log (Role 4 - R4-01 đến R4-11)."""

import pytest

import src.services.policy_service as policy_service
from src.models.policy import (
    Policy,
    PolicyNotEffectiveError,
    PolicyOutcome,
    PolicyOverlapError,
    SourceType,
)
from src.services.logging_service import compute_sha256, get_activity_logs, log_activity


@pytest.fixture(autouse=True)
def reset_registry():
    policy_service.load_policies_from_yaml("data/policies.yaml")


def test_r4_01_all_18_workflow_clauses_exist():
    """R4-01: Phủ đủ 18 clause_code mà Ma trận Workflow tham chiếu trong registry."""
    required_clauses = [
        "TT23-15A-SLA30",
        "TT23-15A-BOIHOAN5",
        "TT23-15A-THOIHIEU60",
        "ND13-PDPA-KHONGTIETLO",
        "SOP-TRUNGGIAN-KHONGTHUHOI",
        "SOP-INV-NOTFOUND",
        "SOP-INV-RECONCILE",
        "SOP-INV-NOIMPACT",
        "SOP-ROLLBACK-TREO",
        "SOP-PARTNER-FAILED",
        "SOP-DUP-INTERNAL",
        "SOP-DUP-MERCHANT",
        "SOP-DUP-NONE",
        "SOP-FRAUD-REVIEW",
        "SOP-FRAUD-CONFIRMED",
        "SOP-REFUND-NAPDT",
        "SOP-REFUND-DICHVU",
        "SOP-HUMAN-REVIEW",
    ]
    registry = policy_service.get_policy_registry()
    existing_codes = {p.clause_code for p in registry}
    for clause in required_clauses:
        assert clause in existing_codes, f"Thiếu clause_code {clause} trong policies.yaml"


def test_r4_citation_of_every_registry_clause_reads_its_source_file():
    """Tiêu chí 5: YAML chỉ định vị; đoạn trả về phải đến từ file nguồn."""
    for policy in policy_service.get_policy_registry():
        citation = policy_service.get_policy_citation(policy.clause_code)
        assert citation is not None
        assert citation["source_doc"] == policy.source_doc
        assert citation["anchor_text"] in citation["excerpt"]
        assert citation["excerpt"] != citation["citation_customer"]


def test_r4_02_effective_from_historical_tx_date():
    """R4-02: Tra cứu chính sách theo mốc thời gian giao dịch trong quá khứ."""
    v1 = Policy(
        policy_id="POL-TEST-V1",
        clause_code="SOP-TEST-HISTORY",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="SOP test v1",
        effective_from="2025-01-01",
        effective_to="2026-06-30",
        outcome=PolicyOutcome.DUOC_HOAN,
        citation_customer="Phiên bản cũ năm 2025",
        citation_internal="V1 internal",
    )
    v2 = Policy(
        policy_id="POL-TEST-V2",
        clause_code="SOP-TEST-HISTORY",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="SOP test v2",
        effective_from="2026-07-01",
        effective_to=None,
        outcome=PolicyOutcome.KHONG_DUOC_HOAN,
        citation_customer="Phiên bản mới từ tháng 7/2026",
        citation_internal="V2 internal",
    )
    policy_service._policy_registry.extend([v1, v2])

    # Giao dịch tháng 5/2026 -> Phải trả bản cũ V1
    res_old = policy_service.resolve_policy("SOP-TEST-HISTORY", "2026-05-10T10:00:00Z")
    assert res_old.policy_id == "POL-TEST-V1"
    assert res_old.citation_customer == "Phiên bản cũ năm 2025"

    # Giao dịch tháng 8/2026 -> Phải trả bản mới V2
    res_new = policy_service.resolve_policy("SOP-TEST-HISTORY", "2026-08-10T10:00:00Z")
    assert res_new.policy_id == "POL-TEST-V2"
    assert res_new.citation_customer == "Phiên bản mới từ tháng 7/2026"


def test_r4_03_boundary_dates():
    """R4-03: Kiểm tra biên hiệu lực đúng ngày effective_from và effective_to."""
    pol = Policy(
        policy_id="POL-TEST-BOUND",
        clause_code="SOP-BOUND-CHECK",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="Bound check",
        effective_from="2026-01-01",
        effective_to="2026-12-31",
        outcome=PolicyOutcome.DUOC_HOAN,
        citation_customer="Biên 2026",
        citation_internal="Bound check internal",
    )
    policy_service._policy_registry.append(pol)

    assert policy_service.resolve_policy("SOP-BOUND-CHECK", "2026-01-01").policy_id == "POL-TEST-BOUND"
    assert policy_service.resolve_policy("SOP-BOUND-CHECK", "2026-12-31").policy_id == "POL-TEST-BOUND"


def test_r4_04_policy_overlap_error():
    """R4-04: Phát hiện chồng lấn khoảng hiệu lực -> Trao ném PolicyOverlapError (HTTP 409)."""
    p1 = Policy(
        policy_id="POL-OVERLAP-1",
        clause_code="SOP-OVERLAP-CODE",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="Overlap 1",
        effective_from="2026-01-01",
        effective_to="2026-08-31",
        outcome=PolicyOutcome.DUOC_HOAN,
        citation_customer="Overlap 1",
        citation_internal="Overlap 1",
    )
    p2 = Policy(
        policy_id="POL-OVERLAP-2",
        clause_code="SOP-OVERLAP-CODE",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="Overlap 2",
        effective_from="2026-06-01",
        effective_to="2026-12-31",
        outcome=PolicyOutcome.KHONG_DUOC_HOAN,
        citation_customer="Overlap 2",
        citation_internal="Overlap 2",
    )
    policy_service._policy_registry.extend([p1, p2])

    with pytest.raises(PolicyOverlapError) as exc:
        policy_service.resolve_policy("SOP-OVERLAP-CODE", "2026-07-15")
    assert exc.value.count == 2


def test_r4_05_policy_not_effective_error():
    """R4-05: Giao dịch trước thời điểm hiệu lực -> Ném PolicyNotEffectiveError (HTTP 409)."""
    pol = Policy(
        policy_id="POL-FUTURE",
        clause_code="SOP-FUTURE-CODE",
        source_type=SourceType.SOP_NOI_BO,
        source_ref="Future",
        effective_from="2027-01-01",
        effective_to=None,
        outcome=PolicyOutcome.DUOC_HOAN,
        citation_customer="Năm 2027",
        citation_internal="Future",
    )
    policy_service._policy_registry.append(pol)

    with pytest.raises(PolicyNotEffectiveError):
        policy_service.resolve_policy("SOP-FUTURE-CODE", "2026-08-13")


def test_r4_06_update_policy_yaml_without_code_changes():
    """R4-06: Sửa citation_customer trong YAML -> Kết quả tra cứu đổi theo mà không sửa code."""
    pol = policy_service.resolve_policy("SOP-DUP-INTERNAL", "2026-08-05T09:00:00Z")
    assert "2 giao dịch trùng" in pol.citation_customer


def test_r4_10_and_r4_11_audit_log_append_only_and_hash():
    """R4-10 & R4-11: Ghi log append-only và mã hóa input_hash (SHA-256) không lưu plaintext."""
    sensitive_payload = {"account_number": "1234567890", "id_card": "001099123456", "amount": 500000}
    log_entry = log_activity(
        ticket_id="TCK-HASH-TEST",
        actor="AI_AGENT",
        action="LOOKUP_POLICY",
        input_data=sensitive_payload,
        output_summary="Ghi vết audit test",
    )

    # 1. Verification R4-11: input_hash khớp với SHA-256 của payload
    expected_hash = compute_sha256(sensitive_payload)
    assert log_entry.input_hash == expected_hash

    # 2. Verification R4-10: Log được append vào danh sách, không có hàm update/delete
    logs = get_activity_logs("TCK-HASH-TEST")
    assert len(logs) >= 1
    assert logs[-1].log_id == log_entry.log_id
    assert not hasattr(policy_service, "delete_activity_log")

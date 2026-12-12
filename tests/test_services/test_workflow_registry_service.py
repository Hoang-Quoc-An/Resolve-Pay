"""Vòng đời registry và 4 ràng buộc governance — `21-workflow-registry.md`.

Mọi test chạy trên một thư mục registry tạm: kích hoạt là ghi đè file thật mà
engine đang đọc, nên không được để test chạm vào bản đang chạy của repo.
"""

import copy

import pytest
import yaml

from src.agents import interpreter
from src.agents.facts import LazyFacts
from src.agents.interpreter import WORKFLOW_VERSION_DIR, evaluate, get_active_workflow
from src.services import workflow_registry_service as registry
from src.services.workflow_registry_service import WorkflowRegistryError

FAILED_DEBITED = {"tx_status": "FAILED", "money_deducted": True, "amount": 1_000_000}


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Registry tạm, tách hẳn khỏi bản đang chạy của repo."""
    target = tmp_path / "workflow_versions"
    target.mkdir()
    seed = (WORKFLOW_VERSION_DIR / "1.0.0.yaml").read_text(encoding="utf-8")
    (target / "1.0.0.yaml").write_text(seed.replace("status: ARCHIVED", "status: ACTIVE"), encoding="utf-8")

    monkeypatch.setattr(interpreter, "WORKFLOW_VERSION_DIR", target)
    monkeypatch.setattr(registry, "WORKFLOW_VERSION_DIR", target)
    monkeypatch.setattr(registry, "DRAFT_STORE", target / "_drafts.json")
    interpreter.invalidate_workflow_cache()
    yield target
    interpreter.invalidate_workflow_cache()


def _edit(payload, rule_id, **changes):
    rule = next(item for item in payload["rules"]["decision_rules"] if item["rule_id"] == rule_id)
    rule["then"].update(changes)
    return payload


def _draft_with_change(author="nv_editor", semver="1.1.0"):
    registry.create_draft(semver, author)
    payload = _edit(copy.deepcopy(registry.get_rules(semver)), "B1", classification="loi_treo_doi_ten")
    registry.save_rules(semver, payload, author)
    return semver


# ------------------------------------------------------------------ soạn draft


def test_draft_luon_sao_chep_tu_ban_active(sandbox):
    draft = registry.create_draft("1.1.0", "nv_editor")

    assert draft.parent_semver == "1.0.0"
    assert draft.status == "DRAFT"
    assert len(draft.payload["rules"]["decision_rules"]) == 20


def test_khong_tao_draft_de_len_ban_da_phat_hanh(sandbox):
    with pytest.raises(WorkflowRegistryError) as error:
        registry.create_draft("1.0.0", "nv_editor")

    assert error.value.error_code == "SEMVER_ALREADY_PUBLISHED"


def test_luu_rule_thieu_clause_code_bi_chan_va_chi_dung_dong(sandbox):
    """Nghiệm thu: `422 WORKFLOW_INVALID` kèm chỉ đúng dòng."""
    registry.create_draft("1.1.0", "nv_editor")
    payload = copy.deepcopy(registry.get_rules("1.1.0"))
    next(r for r in payload["rules"]["decision_rules"] if r["rule_id"] == "C1")["then"].pop("clause_code")

    with pytest.raises(WorkflowRegistryError) as error:
        registry.save_rules("1.1.0", payload, "nv_editor")

    assert error.value.error_code == "WORKFLOW_INVALID"
    assert [finding.rule_id for finding in error.value.findings] == ["C1"]


def test_sua_rule_lam_mo_phong_va_chu_ky_cu_het_hieu_luc(sandbox):
    """Giữ lại là cho phép ký vào một bản rồi đổi ruột sau lưng người ký."""
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_l4_01", "staff_l4", "ok")

    payload = _edit(copy.deepcopy(registry.get_rules(semver)), "B2", classification="doi_them")
    draft = registry.save_rules(semver, payload, "nv_editor")

    assert draft.simulation is None
    assert draft.signatures == []


# ------------------------------------------------------- governance: 4 ràng buộc


def test_chua_mo_phong_thi_chua_ky_duoc(sandbox):
    """Nghiệm thu: `409 SIMULATION_REQUIRED`. W2 → W4 bắt buộc qua W3."""
    semver = _draft_with_change()

    with pytest.raises(WorkflowRegistryError) as error:
        registry.sign(semver, "nv_l4_01", "staff_l4", "ok")

    assert error.value.error_code == "SIMULATION_REQUIRED"


def test_note_bat_buoc_o_moi_phieu_ky(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)

    with pytest.raises(WorkflowRegistryError) as error:
        registry.sign(semver, "nv_l4_01", "staff_l4", "   ")

    assert error.value.error_code == "NOTE_REQUIRED"


def test_cung_mot_nguoi_khong_ky_hai_phieu(sandbox):
    """Nghiệm thu: `400 DUAL_SIGNATURE_DIFFERENT_APPROVER_REQUIRED`."""
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "phiếu một")

    with pytest.raises(WorkflowRegistryError) as error:
        registry.sign(semver, "nv_editor", "workflow_admin", "phiếu hai")

    assert error.value.error_code == "DUAL_SIGNATURE_DIFFERENT_APPROVER_REQUIRED"


def test_mot_chu_ky_chua_kich_hoat_duoc(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_l4_01", "staff_l4", "ok")

    with pytest.raises(WorkflowRegistryError) as error:
        registry.activate(semver, "nv_l4_01")

    assert error.value.error_code == "INSUFFICIENT_SIGNATURES"


def test_thieu_chu_ky_l4_thi_khong_kich_hoat_duoc(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "một")
    registry.sign(semver, "nv_editor_2", "workflow_editor", "hai")

    with pytest.raises(WorkflowRegistryError) as error:
        registry.activate(semver, "nv_editor")

    assert error.value.error_code == "MISSING_L4_SIGNATURE"


# --------------------------------------------------- kích hoạt & tác dụng thật


def test_kich_hoat_doi_ket_qua_cua_ticket_moi(sandbox):
    """Nghiệm thu §4: sửa điều kiện → mô phỏng → 2 người ký → ticket mới theo rule mới."""
    before = evaluate(get_active_workflow(), "tien_chua_ve", LazyFacts(dict(FAILED_DEBITED)))
    assert before.classification == "loi_treo_giao_dich"

    semver = _draft_with_change(author="nv_editor")
    report = registry.run_simulation(semver)
    assert len(report.changes) >= 1

    registry.sign(semver, "nv_editor", "workflow_admin", "đổi nhãn cho rõ")
    registry.sign(semver, "nv_l4_01", "staff_l4", "đã xem diff")
    result = registry.activate(semver, "nv_l4_01")

    assert result == {"semver": "1.1.0", "previous_semver": "1.0.0", "status": "ACTIVE"}
    after = evaluate(get_active_workflow(), "tien_chua_ve", LazyFacts(dict(FAILED_DEBITED)))
    assert after.classification == "loi_treo_doi_ten"


def test_ban_active_cu_chuyen_archived(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "một")
    registry.sign(semver, "nv_l4_01", "staff_l4", "hai")
    registry.activate(semver, "nv_l4_01")

    statuses = {item["semver"]: item["status"] for item in registry.list_versions()}

    assert statuses == {"1.0.0": "ARCHIVED", "1.1.0": "ACTIVE"}


def test_rollback_dua_ticket_moi_ve_rule_cu(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "một")
    registry.sign(semver, "nv_l4_01", "staff_l4", "hai")
    registry.activate(semver, "nv_l4_01")

    registry.rollback("1.0.0", "nv_l4_01", "bản mới phân loại sai")

    outcome = evaluate(get_active_workflow(), "tien_chua_ve", LazyFacts(dict(FAILED_DEBITED)))
    assert outcome.classification == "loi_treo_giao_dich"
    assert get_active_workflow().semver == "1.0.0"


def test_rollback_can_note(sandbox):
    with pytest.raises(WorkflowRegistryError) as error:
        registry.rollback("1.0.0", "nv_l4_01", "")

    assert error.value.error_code == "NOTE_REQUIRED"


def test_rollback_ve_ban_chua_tung_phat_hanh_bi_chan(sandbox):
    with pytest.raises(WorkflowRegistryError) as error:
        registry.rollback("9.9.9", "nv_l4_01", "thử")

    assert error.value.error_code == "TARGET_VERSION_NEVER_ACTIVE"


def test_ban_kich_hoat_ghi_ra_file_hop_le(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "một")
    registry.sign(semver, "nv_l4_01", "staff_l4", "hai")
    registry.activate(semver, "nv_l4_01")

    written = yaml.safe_load((sandbox / "1.1.0.yaml").read_text(encoding="utf-8"))

    assert written["status"] == "ACTIVE"
    assert written["activated_at"]
    from src.services.workflow_validator import validate_workflow

    assert validate_workflow(written) == []


def test_draft_bien_mat_sau_khi_kich_hoat(sandbox):
    semver = _draft_with_change()
    registry.run_simulation(semver)
    registry.sign(semver, "nv_editor", "workflow_admin", "một")
    registry.sign(semver, "nv_l4_01", "staff_l4", "hai")
    registry.activate(semver, "nv_l4_01")

    assert registry.list_drafts() == []


def test_hai_ban_trung_version_id_bi_chan(sandbox):
    """Ticket phải truy được về đúng bộ rule đã áp cho nó."""
    registry.create_draft("1.1.0", "nv_editor")
    payload = copy.deepcopy(registry.get_rules("1.1.0"))
    payload["version_id"] = "WF-000001"  # trùng với bản 1.0.0

    with pytest.raises(WorkflowRegistryError) as error:
        registry.save_rules("1.1.0", payload, "nv_editor")

    assert error.value.error_code == "VERSION_ID_CONFLICT"


def test_semver_trong_noi_dung_phai_khop_ban_dang_luu(sandbox):
    registry.create_draft("1.1.0", "nv_editor")
    payload = copy.deepcopy(registry.get_rules("1.1.0"))
    payload["semver"] = "9.9.9"

    with pytest.raises(WorkflowRegistryError) as error:
        registry.save_rules("1.1.0", payload, "nv_editor")

    assert error.value.error_code == "WORKFLOW_INVALID"


def test_doi_status_giu_nguyen_chu_thich_cua_file(sandbox):
    """Đổi một từ không được xóa phần giải thích vì sao rule xếp thứ tự đó."""
    before = (sandbox / "1.0.0.yaml").read_text(encoding="utf-8")
    comment_lines = [line for line in before.splitlines() if line.startswith("#")]
    assert comment_lines

    registry._set_status("1.0.0", "ARCHIVED")

    after = (sandbox / "1.0.0.yaml").read_text(encoding="utf-8")
    assert [line for line in after.splitlines() if line.startswith("#")] == comment_lines
    assert "status: ARCHIVED" in after

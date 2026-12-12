"""Đóng băng workflow version theo ticket (ADR-004) và ô chọn version của S10."""

import copy
from types import SimpleNamespace

import pytest
import yaml

from src.agents import interpreter
from src.agents.facts import LazyFacts
from src.agents.interpreter import (
    WORKFLOW_VERSION_DIR,
    WorkflowDefinitionError,
    _build_version,
    available_workflow_versions,
    evaluate,
    get_active_workflow,
    get_workflow,
)
from src.api import tickets as tickets_api
from src.main import app
from src.services.db import get_db
from src.services.state_machine import ticket_repo


@pytest.fixture(autouse=True)
def reset_ticket_store():
    ticket_repo.clear()
    yield
    ticket_repo.clear()
    app.dependency_overrides.pop(get_db, None)


def _enable_debug(monkeypatch, enabled: bool = True) -> None:
    monkeypatch.setattr(
        tickets_api,
        "get_settings",
        lambda: SimpleNamespace(enable_debug_investigate=enabled),
    )


def _draft_version(version_id: str = "WF-000002", semver: str = "1.1.0"):
    """Một bản nháp sửa đúng một dòng dữ liệu của rule B1."""
    payload = copy.deepcopy(yaml.safe_load((WORKFLOW_VERSION_DIR / "1.0.0.yaml").read_text(encoding="utf-8")))
    payload["version_id"] = version_id
    payload["semver"] = semver
    payload["status"] = "DRAFT"
    for rule in payload["rules"]["decision_rules"]:
        if rule["rule_id"] == "B1":
            rule["then"]["classification"] = "loi_treo_can_nguoi_xem"
            rule["then"]["target_state"] = "PENDING_HUMAN_REVIEW"
            rule["then"]["creates_proposal"] = False
    return _build_version(payload)


# ------------------------------------------------------------- tra theo version


def test_bo_trong_version_thi_dung_ban_dang_active():
    assert get_workflow(None) is get_active_workflow()


def test_tra_dung_ban_theo_version_id():
    active = get_active_workflow()

    assert get_workflow(active.version_id).version_id == active.version_id


def test_version_khong_ton_tai_bi_chan():
    with pytest.raises(WorkflowDefinitionError, match="WF-KHONG-CO"):
        get_workflow("WF-KHONG-CO")


def test_danh_sach_version_co_ban_active():
    versions = available_workflow_versions()

    assert [version.semver for version in versions] == sorted(version.semver for version in versions)
    assert any(version.status == "ACTIVE" for version in versions)


def test_hai_ban_khac_nhau_cho_ket_qua_khac_nhau_tren_cung_fact():
    """Điều kiện để đóng băng version có ý nghĩa: bản khác thì kết quả khác."""
    facts = {"tx_status": "FAILED", "money_deducted": True, "amount": 1_000_000}

    active = evaluate(get_active_workflow(), "tien_chua_ve", LazyFacts(dict(facts)))
    draft = evaluate(_draft_version(), "tien_chua_ve", LazyFacts(dict(facts)))

    assert active.rule_id == draft.rule_id == "B1"
    assert active.classification == "loi_treo_giao_dich"
    assert draft.classification == "loi_treo_can_nguoi_xem"
    assert active.creates_proposal is True
    assert draft.creates_proposal is False


# ---------------------------------------------------- engine dùng bản đã gán


@pytest.mark.asyncio
async def test_engine_chay_theo_ban_gan_cho_ticket_khong_phai_ban_active(monkeypatch):
    """Ticket giữ bản đã đóng băng; sửa rule sau đó không hồi tố lên nó."""
    from src.agents.nodes import decision_nodes

    draft = _draft_version()
    monkeypatch.setattr(
        decision_nodes,
        "get_workflow",
        lambda version_id: draft if version_id == draft.version_id else get_active_workflow(),
    )
    monkeypatch.setattr(
        decision_nodes,
        "fetch_transaction_status",
        lambda tx_id, user_id: {
            "tx_id": tx_id,
            "status": "FAILED",
            "amount": 1_000_000,
            "money_deducted": True,
            "created_at": "2026-08-05T11:15:00Z",
        },
    )

    def _state(version_id):
        return {
            "ticket_id": f"TCK-FREEZE-{version_id or 'ACTIVE'}",
            "authenticated_user_id": "cus_882",
            "tx_id": "GD-FREEZE",
            "category": "tien_chua_ve",
            "form_data": {"otp_verified": True},
            "state": "INVESTIGATING",
            "workflow_version_id": version_id,
            "activity_logs": [],
        }

    frozen = await decision_nodes.investigate_and_classify_node(_state(draft.version_id))

    assert frozen["classification"] == "loi_treo_can_nguoi_xem"
    assert frozen["state"] == "PENDING_HUMAN_REVIEW"
    assert frozen["decision_trace"]["workflow_version_id"] == draft.version_id


@pytest.mark.asyncio
async def test_ticket_cu_khong_co_cot_thi_roi_ve_ban_active(monkeypatch):
    """Ticket tạo trước khi có cột vẫn chạy được — đúng hành vi trước đó."""
    from src.agents.nodes import decision_nodes

    monkeypatch.setattr(
        decision_nodes,
        "fetch_transaction_status",
        lambda tx_id, user_id: {
            "tx_id": tx_id,
            "status": "FAILED",
            "amount": 1_000_000,
            "money_deducted": False,
            "created_at": "2026-08-05T11:15:00Z",
        },
    )

    result = await decision_nodes.investigate_and_classify_node(
        {
            "ticket_id": "TCK-KHONG-CO-VERSION",
            "authenticated_user_id": "cus_882",
            "tx_id": "GD-CU",
            "category": "tien_chua_ve",
            "form_data": {"otp_verified": True},
            "state": "INVESTIGATING",
            "activity_logs": [],
        }
    )

    assert result["classification"] == "khong_anh_huong_so_du"
    assert result["decision_trace"]["workflow_version_id"] == get_active_workflow().version_id


# --------------------------------------------------------------- S10 · API


@pytest.mark.asyncio
async def test_danh_sach_version_an_khi_tat_co(client, monkeypatch):
    _enable_debug(monkeypatch, False)

    response = await client.get("/api/v1/internal/debug/workflow-versions")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_danh_sach_version_cho_o_chon_cua_s10(client, monkeypatch):
    _enable_debug(monkeypatch)

    response = await client.get("/api/v1/internal/debug/workflow-versions")

    assert response.status_code == 200
    payload = response.json()
    assert payload
    active = next(item for item in payload if item["status"] == "ACTIVE")
    assert active["semver"] == "1.1.0"
    assert active["rule_count"] == 19


@pytest.mark.asyncio
async def test_chay_thu_tra_ve_ban_va_rule_da_khop(client, monkeypatch):
    _enable_debug(monkeypatch)

    response = await client.post(
        "/api/v1/internal/debug/investigate",
        json={
            "tx_id": "GD-3003",
            "category": "tru_tien_hai_lan",
            "authenticated_user_id": "cus_882",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["rule_id"] == "C1"
    assert payload["workflow_semver"] == "1.1.0"
    assert payload["workflow_version_id"] == get_active_workflow().version_id


@pytest.mark.asyncio
async def test_chay_thu_voi_version_khong_ton_tai_tra_404(client, monkeypatch):
    _enable_debug(monkeypatch)

    response = await client.post(
        "/api/v1/internal/debug/investigate",
        json={
            "tx_id": "GD-3003",
            "category": "tru_tien_hai_lan",
            "authenticated_user_id": "cus_882",
            "workflow_version_id": "WF-KHONG-CO",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "WORKFLOW_VERSION_NOT_FOUND"


def test_interpreter_khong_bi_lo_ban_nao_ngoai_thu_muc_seed():
    """Ô chọn chỉ liệt kê bản nạp được, không đoán từ tên file."""
    assert {version.version_id for version in available_workflow_versions()} == {
        interpreter.load_workflow_version(path.stem).version_id for path in WORKFLOW_VERSION_DIR.glob("*.yaml")
    }


@pytest.mark.asyncio
async def test_ticket_moi_duoc_gan_version_ngay_luc_tiep_nhan(client):
    """`workflow_version_id` gán MỘT LẦN lúc tạo ticket, lưu xuống cột."""
    from sqlalchemy import select

    from src.models.ticket import Ticket
    from src.services.db import SessionLocal

    auth = await client.post("/api/v1/auth/verify", json={"phone_number": "0901234567", "otp": "482910"})
    token = auth.json()["session_token"]

    response = await client.post(
        "/api/v1/complaints",
        json={"category": "tru_tien_hai_lan", "reason_code": "trung_2_lan_cung_don", "tx_id": "GD-1103-DISTRACTOR"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    ticket_id = response.json()["ticket_id"]
    with SessionLocal() as session:
        stored = session.scalar(select(Ticket).where(Ticket.ticket_id == ticket_id))
        assert stored is not None
        assert stored.workflow_version_id == get_active_workflow().version_id
    assert ticket_repo.get_ticket(ticket_id)["workflow_version_id"] == get_active_workflow().version_id


def test_sua_rule_co_hieu_luc_ngay_khong_can_restart(tmp_path, monkeypatch):
    """Nghiệm thu R2: đổi một rule trong registry → engine ra kết quả khác.

    Nếu cache khóa theo tên file thì tính năng "quy trình là dữ liệu" mất im
    lặng: quản lý bấm sửa, màn hình báo đã lưu, engine vẫn chạy bản cũ cho tới
    lần khởi động lại sau.
    """
    registry = tmp_path / "workflow_versions"
    registry.mkdir()
    source = (WORKFLOW_VERSION_DIR / "1.0.0.yaml").read_text(encoding="utf-8")
    target = registry / "1.0.0.yaml"
    target.write_text(source, encoding="utf-8")
    monkeypatch.setattr(interpreter, "WORKFLOW_VERSION_DIR", registry)

    facts = {"tx_status": "FAILED", "money_deducted": True, "amount": 1_000_000}
    before = evaluate(interpreter.load_workflow_version("1.0.0"), "tien_chua_ve", LazyFacts(dict(facts)))
    assert before.classification == "loi_treo_giao_dich"

    payload = yaml.safe_load(source)
    for rule in payload["rules"]["decision_rules"]:
        if rule["rule_id"] == "B1":
            rule["then"]["classification"] = "loi_treo_da_sua_qua_registry"
    target.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")

    after = evaluate(interpreter.load_workflow_version("1.0.0"), "tien_chua_ve", LazyFacts(dict(facts)))

    assert after.rule_id == "B1"
    assert after.classification == "loi_treo_da_sua_qua_registry"

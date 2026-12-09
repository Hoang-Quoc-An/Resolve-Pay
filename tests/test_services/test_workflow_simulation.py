"""Mô phỏng & diff — `docs/04-kiem-thu/02-du-lieu-kiem-thu-va-quy-uoc.md`."""

import copy

import pytest
import yaml

from src.agents.interpreter import WORKFLOW_VERSION_DIR, _build_version, get_active_workflow
from src.services.workflow_simulation import (
    ChangeSeverity,
    format_report,
    load_corpus,
    simulate,
    simulate_payload,
)


@pytest.fixture
def payload():
    return copy.deepcopy(yaml.safe_load((WORKFLOW_VERSION_DIR / "1.0.0.yaml").read_text(encoding="utf-8")))


def _rule(payload, rule_id):
    return next(rule for rule in payload["rules"]["decision_rules"] if rule["rule_id"] == rule_id)


def test_corpus_co_du_ca_de_mo_phong():
    assert load_corpus().total >= 18


def test_khong_sua_gi_thi_khong_ca_nao_doi(payload):
    report = simulate_payload(get_active_workflow(), payload)

    assert report.changes == ()
    assert report.unchanged == report.total_cases
    assert report.has_blocking_flags is False


def test_them_proposal_la_muc_do(payload):
    """Không tạo proposal → có tạo proposal: tăng chi tiền."""
    _rule(payload, "C2")["then"].update(
        creates_proposal=True,
        option="hoan_tien_giao_dich_trung",
        amount_source="duplicate_amount",
        target_state="PROPOSED",
    )

    report = simulate_payload(get_active_workflow(), payload)

    change = next(item for item in report.changes if item.case_id == "R2-C2")
    assert change.severity is ChangeSeverity.RED
    assert "tăng chi tiền" in change.label
    assert report.has_blocking_flags


def test_bo_proposal_cung_la_muc_do(payload):
    """Có → không: có thể từ chối khách sai."""
    _rule(payload, "C1")["then"]["creates_proposal"] = False

    report = simulate_payload(get_active_workflow(), payload)

    change = next(item for item in report.changes if item.case_id == "R2-C1")
    assert change.severity is ChangeSeverity.RED
    assert "từ chối khách sai" in change.label


def test_doi_clause_code_khong_doi_ket_qua_tai_chinh_la_muc_xam(payload):
    _rule(payload, "D3")["then"]["clause_code"] = "SOP-REFUND-DADUOCCUNGCAP"

    report = simulate_payload(get_active_workflow(), payload)

    change = next(item for item in report.changes if item.case_id == "R2-D3")
    assert change.severity is ChangeSeverity.GREY


def test_them_yeu_cau_duyet_la_muc_vang(payload):
    _rule(payload, "A2")["then"]["hitl_required"] = True

    report = simulate_payload(get_active_workflow(), payload)

    change = next(item for item in report.changes if item.case_id == "R2-A2")
    assert change.severity is ChangeSeverity.ORANGE


def test_do_lon_hon_duoc_xep_len_dau(payload):
    _rule(payload, "D3")["then"]["clause_code"] = "SOP-REFUND-DADUOCCUNGCAP"
    _rule(payload, "C1")["then"]["creates_proposal"] = False

    report = simulate_payload(get_active_workflow(), payload)
    severities = [change.severity for change in report.changes]

    assert severities == sorted(severities, key=lambda item: {"red": 0, "orange": 1, "grey": 2}[item.value])
    assert severities[0] is ChangeSeverity.RED


def test_do_phu_bang_khong_tren_rule_da_sua_la_co_chan(payload):
    """Kết quả '0 thay đổi' trên rule không được phủ trông y hệt 'thay đổi an toàn'."""
    for rule in payload["rules"]["decision_rules"]:
        if rule["rule_id"] == "D5":
            rule["then"]["classification"] = "doi_nhan_moi"

    report = simulate_payload(get_active_workflow(), payload)
    coverage = {item.rule_id: item for item in report.coverage}

    # D5 là catch-all, corpus có đúng một ca chạm nó nên phải được phủ.
    assert coverage["D5"].modified is True
    assert coverage["D5"].hit_count >= 1
    assert coverage["D5"].uncovered is False


def test_rule_them_moi_khong_duoc_phu_thi_canh_bao(payload):
    payload["rules"]["decision_rules"].append(
        {
            "rule_id": "C9",
            "category": "tru_tien_hai_lan",
            "priority": 5,
            "when": {"duplicate_confirmed": True, "source": "khong_bao_gio_co"},
            "then": {
                "classification": "nhanh_moi",
                "clause_code": "SOP-DUP-NONE",
                "target_state": "NO_ACTION_NEEDED",
                "creates_proposal": False,
                "reason": "nhánh mới chưa có ca nào chạm tới",
            },
        }
    )

    report = simulate_payload(get_active_workflow(), payload)
    coverage = {item.rule_id: item for item in report.coverage}

    assert coverage["C9"].uncovered is True
    assert report.has_blocking_flags is True


def test_rule_da_sua_duoc_liet_ke_dung(payload):
    _rule(payload, "B1")["then"]["classification"] = "doi_ten"
    _rule(payload, "D4")["priority"] = 61

    report = simulate_payload(get_active_workflow(), payload)

    assert set(report.modified_rule_ids) == {"B1", "D4"}


def test_mo_phong_khong_ghi_gi_vao_db(payload, monkeypatch):
    """Mô phỏng không được để lại dấu vết trong ticket thật."""
    from src.services import db

    def _explode(*args, **kwargs):
        raise AssertionError("Mô phỏng không được mở session DB")

    monkeypatch.setattr(db, "SessionLocal", _explode)

    assert simulate_payload(get_active_workflow(), payload).total_cases > 0


def test_mo_phong_khong_goi_lai_tool(payload, monkeypatch):
    """Gọi lại tool cho ra dữ liệu hôm nay, diff sẽ lẫn hai nguyên nhân."""
    from src.agents.nodes import decision_nodes

    def _explode(*args, **kwargs):
        raise AssertionError("Mô phỏng không được gọi tool")

    for name in ("fetch_transaction_status", "fetch_duplicate_transaction", "fetch_fraud_signal"):
        monkeypatch.setattr(decision_nodes, name, _explode)

    assert simulate_payload(get_active_workflow(), payload).changes == ()


def test_mo_phong_tat_dinh(payload):
    _rule(payload, "C1")["then"]["creates_proposal"] = False
    baseline = get_active_workflow()

    first = simulate(baseline, _build_version(payload))
    second = simulate(baseline, _build_version(payload))

    assert first.as_dict() == second.as_dict()


def test_ban_in_cho_nguoi_doc(payload):
    _rule(payload, "C1")["then"]["creates_proposal"] = False
    payload["semver"] = "1.1.0"

    text = format_report(simulate_payload(get_active_workflow(), payload))

    assert "1.0.0 → 1.1.0" in text
    assert "đổi kết quả" in text
    assert "Độ phủ các rule đã sửa" in text

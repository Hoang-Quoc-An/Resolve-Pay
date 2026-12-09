"""7 quy tắc validator — DSL §5. Không pass thì không lưu được, không phải cảnh báo."""

import copy

import pytest
import yaml

from src.agents.interpreter import WORKFLOW_VERSION_DIR
from src.services.workflow_validator import validate_workflow


@pytest.fixture
def payload():
    return copy.deepcopy(yaml.safe_load((WORKFLOW_VERSION_DIR / "1.0.0.yaml").read_text(encoding="utf-8")))


def _rule(payload, rule_id):
    return next(rule for rule in payload["rules"]["decision_rules"] if rule["rule_id"] == rule_id)


def _findings_for(payload, validator_rule):
    return [finding for finding in validate_workflow(payload) if finding.validator_rule == validator_rule]


def test_ban_active_hop_le(payload):
    """Bộ rule đang chạy phải sạch — nếu không thì validator hoặc seed sai."""
    assert validate_workflow(payload) == []


def test_1_thieu_clause_code_bi_chan(payload):
    _rule(payload, "C1")["then"].pop("clause_code")

    findings = _findings_for(payload, 1)

    assert [finding.rule_id for finding in findings] == ["C1"]
    assert "căn cứ chính sách" in findings[0].message


def test_1_clause_code_khong_co_trong_registry(payload):
    _rule(payload, "C1")["then"]["clause_code"] = "SOP-KHONG-TON-TAI"

    findings = _findings_for(payload, 1)

    assert findings and findings[0].rule_id == "C1"


def test_2_thieu_catch_all_thi_ticket_treo_vo_han(payload):
    _rule(payload, "C3")["when"] = {"duplicate_confirmed": False}

    findings = _findings_for(payload, 2)

    assert findings and findings[0].category == "tru_tien_hai_lan"
    assert "quy tắc mặc định" in findings[0].message


def test_2_catch_all_khong_duoc_xet_truoc(payload):
    _rule(payload, "C3")["priority"] = 1

    findings = _findings_for(payload, 2)

    assert findings and findings[0].rule_id == "C3"


def test_3_hai_rule_cung_priority_va_thoa_dong_thoi(payload):
    """Kết quả không được phụ thuộc thứ tự đọc file."""
    _rule(payload, "C2")["priority"] = _rule(payload, "C1")["priority"]
    _rule(payload, "C2")["when"] = {"duplicate_confirmed": True}

    findings = _findings_for(payload, 3)

    assert findings
    assert "thứ tự đọc tệp cấu hình" in findings[0].message


def test_4_dieu_kien_vo_nghiem_la_rule_chet(payload):
    _rule(payload, "B1")["when"] = {"tx_status": "KHONG_CO_TRANG_THAI_NAY"}

    findings = _findings_for(payload, 4)

    assert [finding.rule_id for finding in findings] == ["B1"]


def test_4_rule_bi_che_het_boi_rule_uu_tien_cao_hon(payload):
    """Người viết tưởng nó đang chạy nhưng không."""
    _rule(payload, "C2")["when"] = {"duplicate_confirmed": True, "source": "internal"}

    findings = _findings_for(payload, 4)

    assert [finding.rule_id for finding in findings] == ["C2"]
    assert "che hết" in findings[0].message


def test_5_target_state_ngoai_18_state(payload):
    _rule(payload, "C1")["then"]["target_state"] = "TRANG_THAI_BIA"

    findings = _findings_for(payload, 5)

    assert findings and findings[0].rule_id == "C1"


def test_5_chuyen_tiep_khong_hop_le_theo_state_machine(payload):
    """`EXECUTED` là state hợp lệ nhưng INVESTIGATING không đi thẳng tới đó được."""
    _rule(payload, "C1")["then"]["target_state"] = "EXECUTED"

    findings = _findings_for(payload, 5)

    assert findings and "không hợp lệ theo máy trạng thái" in findings[0].message


def test_6_tao_proposal_khong_duoc_tat_hitl(payload):
    _rule(payload, "C1")["then"]["hitl_required"] = False

    findings = _findings_for(payload, 6)

    assert findings and "không có đường ghi đè" in findings[0].message


def test_6_option_khong_hop_le_khi_tao_proposal(payload):
    _rule(payload, "C1")["then"]["option"] = "chuyen_thang_cho_khach"

    findings = _findings_for(payload, 6)

    assert findings and findings[0].rule_id == "C1"


@pytest.mark.parametrize("bad_source", ["500000", "amount * 0.8", "duplicate_amount + 1"])
def test_7_amount_source_phai_la_ten_fact(payload, bad_source):
    """Cho phép biểu thức ở đây là mở đường cho `amount * 0.8` lọt vào một rule."""
    _rule(payload, "C1")["then"]["amount_source"] = bad_source

    findings = _findings_for(payload, 7)

    assert findings and findings[0].rule_id == "C1"


def test_moi_phat_hien_chi_duoc_vao_dung_dong_rule(payload):
    """W2 phải chỉ được vào dòng sai, không báo chung chung 'bộ rule không hợp lệ'."""
    _rule(payload, "D3")["then"].pop("clause_code")
    _rule(payload, "B4")["then"]["option"] = "sai"

    findings = validate_workflow(payload)

    assert {finding.rule_id for finding in findings} == {"D3", "B4"}
    for finding in findings:
        assert finding.category
        assert finding.as_dict()["validator_rule"] in range(1, 8)


def test_bo_rule_rong_bi_chan():
    assert validate_workflow({"rules": {"decision_rules": []}})

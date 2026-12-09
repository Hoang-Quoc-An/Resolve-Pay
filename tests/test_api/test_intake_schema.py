"""Form tiếp nhận đọc schema từ registry — nửa còn lại của việc mở khóa workflow."""

import pytest

from src.services.intake_schema_service import allowed_reason_codes, public_schema, required_fields


def test_schema_cong_khai_co_du_nam_category_ke_ca_hang_cho_thu_cong():
    schema = public_schema()

    assert [item["value"] for item in schema["categories"]] == [
        "chuyen_nham",
        "tien_chua_ve",
        "tru_tien_hai_lan",
        "hoan_tien",
        "other_problem",
    ]
    assert schema["semver"]


def test_reason_code_lay_tu_registry():
    codes = allowed_reason_codes("tru_tien_hai_lan")

    assert "trung_2_lan_cung_don" in codes
    assert "service_not_provided" not in codes


def test_hoan_tien_bat_buoc_hai_field_khach_tu_khai():
    assert required_fields("hoan_tien") == ["merchant_type", "service_delivered"]
    assert required_fields("chuyen_nham") == []
    assert required_fields("other_problem") == ["note"]


def test_merchant_type_hien_thi_khop_voi_rule_bang_d():
    """Form phải cho khách chọn đúng những giá trị mà bảng D biết xử lý."""
    from src.agents.interpreter import get_active_workflow

    offered = {item["value"] for item in public_schema()["merchant_types"]}
    used_by_rules = {
        rule.when["merchant_type"]
        for rule in get_active_workflow().rules_by_category["hoan_tien"]
        if "merchant_type" in rule.when
    }

    assert used_by_rules <= offered


def test_registry_hong_thi_van_tiep_nhan_duoc_khieu_nai(monkeypatch):
    """Mất một nhánh mới còn hơn mất cả cổng tiếp nhận."""
    from src.agents.interpreter import WorkflowDefinitionError
    from src.services import intake_schema_service

    def _explode():
        raise WorkflowDefinitionError("registry hỏng")

    monkeypatch.setattr(intake_schema_service, "get_active_workflow", _explode)

    assert "trung_2_lan_cung_don" in allowed_reason_codes("tru_tien_hai_lan")
    assert required_fields("hoan_tien") == ["merchant_type", "service_delivered"]


@pytest.mark.asyncio
async def test_endpoint_tra_schema_cho_form_khach(client):
    response = await client.get("/api/v1/workflows/intake-schema")

    assert response.status_code == 200
    payload = response.json()
    assert payload["categories"]
    assert payload["merchant_types"]

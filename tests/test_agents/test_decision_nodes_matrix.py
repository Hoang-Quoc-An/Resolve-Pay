"""Kiểm thử ma trận quy trình 4 Bảng A, B, C, D của Decision Engine Nodes (Exhaustive Coverage)."""

from datetime import datetime
from uuid import uuid4

import pytest

from src.agents.nodes import decision_nodes
from src.agents.nodes.decision_nodes import investigate_and_classify_node
from src.agents.state import AgentState, TicketState
from src.services.logging_service import get_activity_logs

pytestmark = pytest.mark.usefixtures("engine_database")


# =====================================================================
# BẢNG A — Category: chuyen_nham
# =====================================================================


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_success_fraud_none():
    """Bảng A: tx_status SUCCESS, fraud_flag none -> tranh_chap_dan_su, AWAITING_RECIPIENT, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-A-1",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "tranh_chap_dan_su"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.AWAITING_RECIPIENT.value
    assert res.get("proposal") is None


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_success_fraud_suspected():
    """Bảng A: tx_status SUCCESS, fraud_flag suspected -> nghi_van_gian_lan, ESCALATED_FRAUD, hitl=True."""
    state: AgentState = {
        "ticket_id": "TCK-A-2",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-4004",  # GD-4004 có amount 5.000.000đ -> fraud_flag = suspected
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "nghi_van_gian_lan"
    assert res["hitl_required"] is True
    assert res["state"] == TicketState.ESCALATED_FRAUD.value


@pytest.mark.asyncio
async def test_table_a_escalation_chi_ghi_mot_ban_ghi_nhat_ky():
    """A3 chỉ được sinh đúng một dòng `tool.escalate_to_human`.

    `_run_tool` là chốt ghi nhật ký chung cho cả năm tool. Khi `escalate_to_human`
    tự ghi thêm một dòng nữa, mỗi lần leo thang sinh hai bản ghi trùng và trang
    theo dõi của khách in hai lần "Chuyển chuyên viên phụ trách".
    """
    # `data/pytest.db` sống qua nhiều lần chạy nên nhật ký của lần trước vẫn còn;
    # mã ticket ngẫu nhiên đảm bảo phép đếm chỉ thấy bản ghi của lần chạy này.
    ticket_id = f"TCK-A-2-LOG-{uuid4().hex[:8]}"
    state: AgentState = {
        "ticket_id": ticket_id,
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-4004",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    await investigate_and_classify_node(state)

    escalations = [log for log in get_activity_logs(ticket_id) if log.action == "tool.escalate_to_human"]
    assert len(escalations) == 1


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_success_fraud_confirmed():
    """Bảng A: tx_status SUCCESS, fraud_flag confirmed -> gian_lan_xac_nhan, ESCALATED_FRAUD, hitl=True."""
    state: AgentState = {
        "ticket_id": "TCK-A-3",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001-FRAUD",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "gian_lan_xac_nhan"
    assert res["hitl_required"] is True
    assert res["state"] == TicketState.ESCALATED_FRAUD.value


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_tx_failed():
    """Bảng A: tx_status != SUCCESS (ví dụ FAILED) -> du_lieu_khong_khop, NO_ACTION_NEEDED, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-A-4",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-2002-FAILED",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "du_lieu_khong_khop"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value


# =====================================================================
# BẢNG B — Category: tien_chua_ve
# =====================================================================


@pytest.mark.asyncio
async def test_table_b_tien_chua_ve_pending_processing():
    """Bảng B: tx_status PENDING/PROCESSING -> cho_doi_soat_doi_tac, AWAITING_PARTNER, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-B-1",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-2002",
        "category": "tien_chua_ve",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "cho_doi_soat_doi_tac"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.AWAITING_PARTNER.value
    assert datetime.fromisoformat(res["sla_deadline"].replace("Z", "+00:00"))
    assert res["clause_code"] == "TT23-15A-SLA30"


@pytest.mark.asyncio
async def test_table_b_tien_chua_ve_failed_money_deducted():
    """Bảng B: tx_status FAILED + money_deducted=True -> loi_treo_giao_dich, PROPOSED, hitl=True."""
    state: AgentState = {
        "ticket_id": "TCK-B-2",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-2002-FAILED",
        "category": "tien_chua_ve",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "loi_treo_giao_dich"
    assert res["hitl_required"] is True
    assert res["state"] == TicketState.PROPOSED.value
    assert res["proposal"]["option"] == "rollback_ky_thuat"
    assert res["proposal"]["clause_code"] == "SOP-ROLLBACK-TREO"
    assert res["proposal"]["risk_score"] == res["fraud_info"]["risk_score"]
    assert res["proposal"]["fraud_flag"] == res["fraud_info"]["fraud_flag"]
    assert "check_fraud_signal" in {
        event.get("tool_name") for event in res["activity_logs"] if event.get("action") == "tool_call"
    }


@pytest.mark.asyncio
async def test_table_b_failed_without_money_deduction_has_no_proposal(monkeypatch):
    """B2 chỉ khớp FAILED + money_deducted=False và tuyệt đối không dựng proposal."""

    def mock_fetch_status(tx_id, auth_user_id):
        return {
            "tx_id": tx_id,
            "status": "FAILED",
            "amount": 1500000,
            "money_deducted": False,
        }

    monkeypatch.setattr(decision_nodes, "fetch_transaction_status", mock_fetch_status)
    state: AgentState = {
        "ticket_id": "TCK-B-2-NO-DEDUCT",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-B2",
        "category": "tien_chua_ve",
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }

    res = await investigate_and_classify_node(state)

    assert res["classification"] == "khong_anh_huong_so_du"
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value
    assert res["clause_code"] == "SOP-INV-NOIMPACT"
    assert res.get("proposal") is None


@pytest.mark.parametrize(
    ("tx_id", "classification", "expected_state", "clause_code"),
    [
        ("GD-PARTNER-FAILED", "loi_phia_doi_tac", TicketState.PROPOSED, "SOP-PARTNER-FAILED"),
        ("GD-PARTNER-ON-TIME", "can_doi_chieu_them", TicketState.NO_ACTION_NEEDED, "SOP-INV-RECONCILE"),
        ("GD-PARTNER-TIMEOUT", "cho_doi_soat_doi_tac", TicketState.AWAITING_PARTNER, "TT23-15A-SLA30"),
    ],
)
@pytest.mark.asyncio
async def test_table_b_partner_outcomes(tx_id, classification, expected_state, clause_code):
    """B3-B5 rẽ đúng cả ba partner outcome, timeout được coi là delayed."""
    state: AgentState = {
        "ticket_id": f"TCK-{tx_id}",
        "authenticated_user_id": "cus_882",
        "tx_id": tx_id,
        "category": "tien_chua_ve",
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }

    res = await investigate_and_classify_node(state)

    assert res["classification"] == classification
    assert res["state"] == expected_state.value
    assert res["clause_code"] == clause_code


@pytest.mark.asyncio
async def test_table_b_tien_chua_ve_success_no_proposal():
    """Bảng B: tx_status SUCCESS + money_deducted=True -> can_doi_chieu_them, NO_ACTION_NEEDED, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-B-3",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "tien_chua_ve",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "can_doi_chieu_them"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value
    assert res.get("proposal") is None


# =====================================================================
# BẢNG C — Category: tru_tien_hai_lan
# =====================================================================


@pytest.mark.asyncio
async def test_table_c_tru_tien_hai_lan_internal():
    """Bảng C: dup_confirmed=True, source=internal -> trung_lap_ky_thuat, PROPOSED, hitl=True."""
    state: AgentState = {
        "ticket_id": "TCK-C-1",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True, "account_id": "acc_882"},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "trung_lap_ky_thuat"
    assert res["hitl_required"] is True
    assert res["state"] == TicketState.PROPOSED.value
    assert res["proposal"]["option"] == "hoan_tien_giao_dich_trung"


@pytest.mark.asyncio
async def test_table_c_tru_tien_hai_lan_merchant_third_party(monkeypatch):
    """Bảng C: duplicate phía merchant phải chờ merchant và chưa tạo proposal."""

    def mock_fetch_dup(tx_id, auth_user_id):
        return {
            "duplicate_confirmed": True,
            "matched_tx_id": "GD-3004",
            "duplicate_amount": 3200000,
            "source": "merchant_third_party",
        }

    monkeypatch.setattr(decision_nodes, "fetch_duplicate_transaction", mock_fetch_dup)

    state: AgentState = {
        "ticket_id": "TCK-C-2",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True, "account_id": "acc_882"},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "cho_merchant_xac_nhan"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.AWAITING_MERCHANT.value
    assert res["clause_code"] == "SOP-DUP-MERCHANT"
    assert res.get("proposal") is None


@pytest.mark.asyncio
async def test_table_c_tru_tien_hai_lan_not_duplicate():
    """Bảng C: dup_confirmed=False -> khong_du_can_cu, NO_ACTION_NEEDED, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-C-3",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",  # Không trùng lặp
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True, "account_id": "acc_882"},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "khong_du_can_cu"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value


# =====================================================================
# BẢNG D — Category: hoan_tien
# =====================================================================


@pytest.mark.asyncio
async def test_table_d_hoan_tien_nap_dien_thoai():
    """Bảng D: merchant_type=nap_dien_thoai -> khong_du_dieu_kien, NO_ACTION_NEEDED, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-D-1",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "hoan_tien",
        "form_data": {
            "otp_verified": True,
            "merchant_type": "nap_dien_thoai",
            "service_delivered": True,
        },
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "khong_du_dieu_kien"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value
    assert res["clause_code"] == "SOP-REFUND-NAPDT"


@pytest.mark.asyncio
async def test_table_d_hoan_tien_hoc_phi_service_not_delivered():
    """Bảng D: merchant_type=hoc_phi & service_delivered=False -> du_dieu_kien_hoan, PROPOSED, hitl=True."""
    state: AgentState = {
        "ticket_id": "TCK-D-2",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-4004",
        "category": "hoan_tien",
        "form_data": {"otp_verified": True, "merchant_type": "hoc_phi", "service_delivered": False},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "du_dieu_kien_hoan"
    assert res["hitl_required"] is True
    assert res["state"] == TicketState.PROPOSED.value
    assert res["proposal"]["option"] == "hoan_tien_dich_vu_loi"
    assert res["evidence"] == [
        "form_declared_merchant_type_hoc_phi",
        "form_declared_service_delivered_false",
    ]


@pytest.mark.asyncio
async def test_table_d_hoan_tien_hoc_phi_service_delivered():
    """Bảng D: merchant_type=hoc_phi & service_delivered=True -> khong_du_dieu_kien, NO_ACTION_NEEDED, hitl=False."""
    state: AgentState = {
        "ticket_id": "TCK-D-3",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-4004",
        "category": "hoan_tien",
        "form_data": {"otp_verified": True, "merchant_type": "hoc_phi", "service_delivered": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "khong_du_dieu_kien"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.NO_ACTION_NEEDED.value


@pytest.mark.asyncio
async def test_table_d_hoan_tien_ung_dung_ben_thu_ba():
    """Bảng D: merchant_type=ung_dung_ben_thu_ba -> chờ merchant, không proposal."""
    state: AgentState = {
        "ticket_id": "TCK-D-4",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "hoan_tien",
        "form_data": {
            "otp_verified": True,
            "merchant_type": "ung_dung_ben_thu_ba",
            "service_delivered": False,
        },
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    res = await investigate_and_classify_node(state)
    assert res["classification"] == "cho_merchant"
    assert res["hitl_required"] is False
    assert res["state"] == TicketState.AWAITING_MERCHANT.value
    assert res["clause_code"] == "SOP-REFUND-3RDPARTY"


@pytest.mark.asyncio
async def test_table_d_missing_context_is_rejected():
    """Bảng D không suy diễn hay cấp giá trị mặc định cho dữ liệu khách tự khai."""
    state: AgentState = {
        "ticket_id": "TCK-D-MISSING",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "hoan_tien",
        "form_data": {"merchant_type": "hoc_phi"},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }

    with pytest.raises(ValueError, match="MISSING_REFUND_CONTEXT"):
        await investigate_and_classify_node(state)


@pytest.mark.asyncio
async def test_table_d_merchant_type_khac_goes_to_human_review():
    """D5 có căn cứ và chuyển sang hàng chờ phân loại thủ công."""
    state: AgentState = {
        "ticket_id": "TCK-D-OTHER",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "hoan_tien",
        "form_data": {"merchant_type": "khac", "service_delivered": False},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }

    res = await investigate_and_classify_node(state)

    assert res["classification"] == "can_nhan_vien_xem_xet"
    assert res["clause_code"] == "SOP-HUMAN-REVIEW"
    assert res["state"] == TicketState.PENDING_HUMAN_REVIEW.value
    assert res["evidence"] == [
        "form_declared_merchant_type_khac",
        "form_declared_service_delivered_false",
    ]

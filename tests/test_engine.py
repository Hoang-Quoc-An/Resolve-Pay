import pytest

from src.agents.graph import agent
from src.agents.nodes.decision_nodes import verify_identity_node
from src.agents.state import AgentState, ProposalStatus, TicketState
from src.services.state_machine import is_valid_transition, transition_state

pytestmark = pytest.mark.usefixtures("engine_database")


def test_state_machine_valid_transitions():
    """Test 1: Kiểm tra tính đúng đắn của ma trận chuyển đổi trạng thái State Machine."""
    assert is_valid_transition(TicketState.NEW, TicketState.VERIFYING_IDENTITY) is True
    assert is_valid_transition(TicketState.VERIFYING_IDENTITY, TicketState.INVESTIGATING) is True
    assert is_valid_transition(TicketState.INVESTIGATING, TicketState.PROPOSED) is True
    assert is_valid_transition(TicketState.PROPOSED, TicketState.PENDING_APPROVAL) is True
    assert is_valid_transition(TicketState.PENDING_APPROVAL, TicketState.APPROVED) is True
    assert is_valid_transition(TicketState.APPROVED, TicketState.EXECUTING) is True
    assert is_valid_transition(TicketState.EXECUTING, TicketState.EXECUTED) is True
    assert is_valid_transition(TicketState.EXECUTED, TicketState.CLOSED) is True

    # Trạng thái KHÔNG HỢP LỆ (Nhảy cóc)
    assert is_valid_transition(TicketState.NEW, TicketState.EXECUTED) is False
    assert is_valid_transition(TicketState.INVESTIGATING, TicketState.EXECUTED) is False


def test_state_machine_invalid_transition_raises():
    """Test 2: Cố tình chuyển đổi trạng thái không hợp lệ phải quăng lỗi ValueError."""
    state: AgentState = {"state": TicketState.NEW.value, "activity_logs": []}
    with pytest.raises(ValueError, match="Chuyển trạng thái KHÔNG HỢP LỆ"):
        transition_state(state, TicketState.EXECUTED)


@pytest.mark.asyncio
async def test_verify_identity_node_state_consistency():
    """Test 3: Kiểm tra tính nhất quán dữ liệu activity_logs khi qua verify_identity_node từ state NEW."""
    initial_state: AgentState = {
        "ticket_id": "TCK-000",
        "state": TicketState.NEW.value,
        "form_data": {"otp_verified": True},
        "activity_logs": [],
    }

    res = await verify_identity_node(initial_state)

    assert res["state"] == TicketState.INVESTIGATING.value
    # Phải ghi nhận cả 2 bước chuyển trạng thái trong activity_logs
    logs = res["activity_logs"]
    assert len(logs) == 2
    assert logs[0]["from_state"] == TicketState.NEW.value
    assert logs[0]["to_state"] == TicketState.VERIFYING_IDENTITY.value
    assert logs[1]["from_state"] == TicketState.VERIFYING_IDENTITY.value
    assert logs[1]["to_state"] == TicketState.INVESTIGATING.value


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_tranh_chap_dan_su():
    """Test 4: Bảng A (chuyen_nham) - Giao dịch bình thường -> Tranh chấp dân sự, không tạo proposal."""
    initial_state: AgentState = {
        "ticket_id": "TCK-101",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "tranh_chap_dan_su"
    assert result["hitl_required"] is False
    assert result["state"] == TicketState.AWAITING_RECIPIENT.value
    assert result["clause_code"] == "SOP-TRUNGGIAN-KHONGTHUHOI"
    assert result.get("proposal") is None


@pytest.mark.asyncio
async def test_table_a_chuyen_nham_gian_lan():
    """Test 5: Bảng A (chuyen_nham) - Phát hiện tín hiệu gian lận -> ESCALATED_FRAUD."""
    initial_state: AgentState = {
        "ticket_id": "TCK-102",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001-FRAUD",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "gian_lan_xac_nhan"
    assert result["hitl_required"] is True
    assert result["state"] == TicketState.ESCALATED_FRAUD.value


@pytest.mark.asyncio
async def test_table_b_tien_chua_ve_loi_treo():
    """Test 6: Bảng B (tien_chua_ve) - Giao dịch FAILED + bị trừ tiền -> Đề xuất rollback & rẽ PENDING_APPROVAL."""
    initial_state: AgentState = {
        "ticket_id": "TCK-201",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-2002-FAILED",
        "category": "tien_chua_ve",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "loi_treo_giao_dich"
    assert result["hitl_required"] is True
    assert result["state"] == TicketState.PENDING_APPROVAL.value
    assert result["proposal"]["option"] == "rollback_ky_thuat"
    assert result["proposal"]["amount"] == 1500000
    assert result["proposal"]["status"] == ProposalStatus.AWAITING_APPROVAL.value
    assert {event.get("tool_name") for event in result["activity_logs"]} >= {
        "check_fraud_signal",
        "propose_resolution",
        "request_human_approval",
    }


@pytest.mark.asyncio
async def test_table_c_tru_tien_hai_lan():
    """Test 7: Bảng C (tru_tien_hai_lan) - Trùng lặp hệ thống -> Đề xuất hoan_tien_giao_dich_trung & PENDING_APPROVAL."""
    initial_state: AgentState = {
        "ticket_id": "TCK-301",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "trung_lap_ky_thuat"
    assert result["hitl_required"] is True
    assert result["state"] == TicketState.PENDING_APPROVAL.value
    assert result["proposal"]["option"] == "hoan_tien_giao_dich_trung"
    assert result["proposal"]["amount"] == 3200000


@pytest.mark.asyncio
async def test_table_d_hoan_tien_dieu_kien():
    """Test 8: Bảng D (hoan_tien) - Học phí dịch vụ chưa cung cấp -> Đủ điều kiện hoàn & PENDING_APPROVAL."""
    initial_state: AgentState = {
        "ticket_id": "TCK-401",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-4004",
        "category": "hoan_tien",
        "form_data": {
            "otp_verified": True,
            "merchant_type": "hoc_phi",
            "service_delivered": False,
        },
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "du_dieu_kien_hoan"
    assert result["hitl_required"] is True
    assert result["state"] == TicketState.PENDING_APPROVAL.value
    assert result["proposal"]["option"] == "hoan_tien_dich_vu_loi"
    assert result["proposal"]["amount"] == 5000000


@pytest.mark.asyncio
async def test_tool_error_handling_403_pdpa_violation():
    """Test 9: Xử lý lỗi PDPA 403 (không chính chủ giao dịch) -> Dừng ngay lập tức & CLOSED."""
    initial_state: AgentState = {
        "ticket_id": "TCK-999",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_HACKER",  # Sai owner
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["state"] == TicketState.CLOSED.value
    assert "NOT_OWNER" in result["error"]


@pytest.mark.asyncio
async def test_tool_error_handling_404_not_found():
    """Test 10: Xử lý lỗi 404_TX_NOT_FOUND (không tìm thấy giao dịch) -> du_lieu_khong_khop & NO_ACTION_NEEDED."""
    initial_state: AgentState = {
        "ticket_id": "TCK-404",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-NON-EXISTENT",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "du_lieu_khong_khop"
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value


@pytest.mark.asyncio
async def test_verify_identity_missing_otp_fail_closed():
    """Test 11: Thiếu otp_verified trong form_data -> Mặc định False -> CLOSED (Fail-Closed)."""
    initial_state: AgentState = {
        "ticket_id": "TCK-FAIL-OTP",
        "state": TicketState.NEW.value,
        "form_data": {},
        "activity_logs": [],
    }

    res = await verify_identity_node(initial_state)

    assert res["state"] == TicketState.CLOSED.value
    assert res["error"] == "Xác thực danh tính không hợp lệ (OTP FAIL)"


@pytest.mark.asyncio
async def test_missing_authenticated_user_id_pdpa_closed():
    """Test 12: Thiếu authenticated_user_id -> Không mặc định cus_882 -> Lỗi PDPA 403 & CLOSED."""
    initial_state: AgentState = {
        "ticket_id": "TCK-NO-AUTH",
        "customer_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["state"] == TicketState.CLOSED.value
    assert "NOT_OWNER" in result["error"]


@pytest.mark.asyncio
async def test_table_b_tien_chua_ve_success_tx_no_rollback():
    """Test 13: Bảng B (tien_chua_ve) - Giao dịch SUCCESS + money_deducted=True -> can_doi_chieu_them, KHÔNG tạo proposal."""
    initial_state: AgentState = {
        "ticket_id": "TCK-202-SUCCESS",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",  # GD-1001 status là SUCCESS, money_deducted=True
        "category": "tien_chua_ve",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "can_doi_chieu_them"
    assert result["hitl_required"] is False
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    assert result.get("proposal") is None


@pytest.mark.asyncio
async def test_table_d_hoan_tien_from_form_data():
    """Test 14: Bảng D (hoan_tien) - Đọc merchant_type và service_delivered từ form_data -> khong_du_dieu_kien."""
    initial_state: AgentState = {
        "ticket_id": "TCK-402-FORM",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "hoan_tien",
        "form_data": {
            "otp_verified": True,
            "merchant_type": "nap_dien_thoai",
            "service_delivered": True,
        },
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "khong_du_dieu_kien"
    assert result["hitl_required"] is False
    assert result["state"] == TicketState.NO_ACTION_NEEDED.value
    assert result.get("proposal") is None


@pytest.mark.asyncio
async def test_table_c_merchant_third_party_no_proposal(monkeypatch):
    """Test 15: Bảng C (tru_tien_hai_lan) - Trùng lặp phía Merchant -> cho_merchant_xac_nhan, hitl_required=False, KHÔNG tạo proposal."""
    from src.agents.nodes import decision_nodes

    def mock_fetch_dup(tx_id, auth_user_id):
        return {
            "duplicate_confirmed": True,
            "matched_tx_id": "GD-3004",
            "duplicate_amount": 3200000,
            "source": "merchant_third_party",
        }

    monkeypatch.setattr(decision_nodes, "fetch_duplicate_transaction", mock_fetch_dup)

    initial_state: AgentState = {
        "ticket_id": "TCK-302-MERCHANT",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "cho_merchant_xac_nhan"
    assert result["hitl_required"] is False
    assert result["state"] == TicketState.AWAITING_MERCHANT.value
    assert result.get("proposal") is None

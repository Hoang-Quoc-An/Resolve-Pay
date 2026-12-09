import pytest

from src.agents.graph import agent
from src.agents.state import TicketState

pytestmark = pytest.mark.usefixtures("engine_database")


@pytest.mark.asyncio
async def test_agent_basic_flow():
    """Test luồng thực thi cơ bản của LangGraph Agent với Ticket đầu vào."""
    initial_state = {
        "ticket_id": "TCK-TEST-001",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)
    assert isinstance(result, dict)
    assert "response_message" in result
    assert result["classification"] == "tranh_chap_dan_su"


@pytest.mark.asyncio
async def test_agent_state_structure():
    """Test cấu trúc AgentState kết quả trả về sau khi thực thi StateGraph."""
    initial_state = {
        "ticket_id": "TCK-TEST-002",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)
    assert isinstance(result, dict)
    assert "ticket_id" in result
    assert "state" in result
    assert "activity_logs" in result
    assert result["state"] == TicketState.PENDING_APPROVAL.value


@pytest.mark.asyncio
async def test_reason_code_khac_bypasses_investigation_matrix(monkeypatch):
    """Lý do Khác dừng ở hàng chờ thủ công, không gọi tool giao dịch."""
    from src.agents.nodes import decision_nodes

    def fail_if_called(*args, **kwargs):
        raise AssertionError("investigation tool must not be called")

    monkeypatch.setattr(decision_nodes, "fetch_transaction_status", fail_if_called)
    initial_state = {
        "ticket_id": "TCK-OTHER-001",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "reason_code": "khac",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }

    result = await agent.ainvoke(initial_state)

    assert result["classification"] == "can_nhan_vien_xem_xet"
    assert result["clause_code"] == "SOP-HUMAN-REVIEW"
    assert result["state"] == TicketState.PENDING_HUMAN_REVIEW.value
    assert "phân loại thủ công" in result["response_message"]

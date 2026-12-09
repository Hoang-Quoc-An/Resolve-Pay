"""Kiểm thử Khả năng Khôi phục Lỗi & Ngoại lệ (Resilience & Exception Recovery)."""

import pytest

from src.agents.graph import agent
from src.agents.nodes.decision_nodes import investigate_and_classify_node
from src.agents.state import AgentState, TicketState
from src.services.state_machine import ticket_repo

pytestmark = pytest.mark.usefixtures("engine_database")


@pytest.mark.asyncio
async def test_agent_background_task_failure_recovery(client, monkeypatch):
    """Khi background task của Agent gặp ngoại lệ bất ngờ, ticket được tự động đưa về CLOSED kèm log error."""
    ticket_id = "TCK-ERR-RES-01"

    async def mock_crashing_ainvoke(*args, **kwargs):
        raise RuntimeError("Gửi sự cố máy chủ bất ngờ (Mock Database Crash)")

    monkeypatch.setattr(agent, "ainvoke", mock_crashing_ainvoke)

    dispatch_res = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert dispatch_res.status_code == 200

    detail_res = await client.get(f"/api/v1/tickets/{ticket_id}", headers={"X-User-Id": "cus_882"})
    assert detail_res.status_code == 200
    ticket_data = detail_res.json()

    assert ticket_data["state"] == TicketState.CLOSED.value

    # Kiểm tra log activity ghi nhận lý do thất bại
    stored_ticket = ticket_repo.get_ticket(ticket_id)
    assert stored_ticket["error"].startswith("AGENT_ERROR")
    logs = stored_ticket["activity_logs"]
    assert any("Mock Database Crash" in log.get("reason", "") for log in logs)


@pytest.mark.asyncio
async def test_invalid_category_handled_gracefully():
    """Truyền category không nằm trong Bảng A, B, C, D -> Chuyển CLOSED và ném lỗi rõ ràng."""
    state: AgentState = {
        "ticket_id": "TCK-ERR-RES-02",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "category_khong_ton_tai",
        "form_data": {"otp_verified": True},
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }

    res = await investigate_and_classify_node(state)
    assert res["state"] == TicketState.CLOSED.value
    assert res["error"] == "Category khiếu nại không hợp lệ"

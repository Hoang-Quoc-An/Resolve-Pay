import pytest
from sqlalchemy import delete, inspect

from src.api import auth, complaints
from src.models.ticket import Ticket
from src.services.db import SessionLocal, engine


@pytest.fixture(autouse=True)
def reset_nv1_in_memory_state():
    """Giữ các test OTP/ticket độc lập ở cả cache và persistence store."""
    auth.otp_attempts.clear()
    auth.otp_locked_until.clear()
    auth.active_sessions.clear()
    complaints.created_complaints.clear()
    if inspect(engine).has_table("ticket"):
        with SessionLocal.begin() as db:
            db.execute(delete(Ticket))


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_chat_empty_message(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_dispatch_ticket_duplicate_conflict_409(client):
    """Gửi 2 request POST /tickets cho cùng 1 ticket_id phải trả về lỗi 409 ALREADY_PROCESSING."""
    ticket_id = "TCK-DUP-RACE-001"
    res1 = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert res1.status_code == 200

    res2 = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert res2.status_code == 409
    detail = res2.json()["detail"]
    assert detail["error_code"] == "ALREADY_PROCESSING"


@pytest.mark.asyncio
async def test_dispatch_ticket_exception_handling_closes_ticket(client, monkeypatch):
    """Khi background task của agent bị lỗi, ticket được chuyển sang CLOSED thay vì kẹt ở state cũ."""
    from src.agents.graph import agent

    async def mock_failing_ainvoke(*args, **kwargs):
        raise RuntimeError("Gõ lỗi hệ thống giả lập")

    monkeypatch.setattr(agent, "ainvoke", mock_failing_ainvoke)

    ticket_id = "TCK-FAIL-AGENT-001"
    res = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert res.status_code == 200

    detail = await client.get(f"/api/v1/tickets/{ticket_id}", headers={"X-User-Id": "cus_882"})
    assert detail.status_code == 200
    assert detail.json()["state"] == "CLOSED"


@pytest.mark.asyncio
async def test_customer_timeline_khong_lo_ghi_chep_noi_bo(client):
    """Dòng thời gian gửi khách chỉ gồm bước điều tra, không kèm mô tả kỹ thuật.

    `activity_log` là sổ nội bộ: `output_summary` mang mã phiên bản quy trình,
    mã rule và mã đề xuất. Trước đây toàn bộ sổ này được đổ thẳng vào phản hồi
    của cổng khách, nên khách đọc được `WF-000001`, `rule_id=C1`, `RP-3DC074`
    ngay trên trang theo dõi. Endpoint phải lọc bằng allowlist và bỏ hẳn
    `summary`.
    """
    from src.agents.state import TicketState
    from src.services.logging_service import log_activity
    from src.services.state_machine import ticket_repo

    ticket_id = "TCK-LEAK-CHECK-01"
    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": "cus_882",
            "category": "tru_tien_hai_lan",
            "state": TicketState.PENDING_APPROVAL.value,
            "created_at": "2026-08-05T09:00:00Z",
        },
    )

    log_activity(
        action="tool.check_duplicate_transaction",
        ticket_id=ticket_id,
        output_summary="duplicate_confirmed=True;matched_tx_id=GD-3003",
    )
    log_activity(
        action="decision_trace",
        ticket_id=ticket_id,
        output_summary="workflow_version_id=WF-000001;rule_id=C1;target_state=PROPOSED",
    )
    log_activity(
        action="classification",
        ticket_id=ticket_id,
        output_summary='{"classification": "trung_lap_ky_thuat", "clause_code": "SOP-DUP-INTERNAL"}',
    )
    log_activity(
        action="sla_breach",
        ticket_id=ticket_id,
        output_summary="Quá hạn SLA, nâng cấp duyệt từ L3 lên L4",
    )

    detail = await client.get(f"/api/v1/tickets/{ticket_id}", headers={"X-User-Id": "cus_882"})
    assert detail.status_code == 200
    body = detail.json()

    actions = {item["action"] for item in body["timeline"]}
    assert "tool.check_duplicate_transaction" in actions
    # Ghi chép nội bộ và bước tiếp nhận (giao diện đã dựng sẵn) đều bị lọc.
    assert actions.isdisjoint({"decision_trace", "classification", "sla_breach", "CREATE_TICKET"})

    # Không mục nào còn mang mô tả kỹ thuật.
    assert all("summary" not in item for item in body["timeline"])

    # Chốt lại bằng chính chuỗi đã rò rỉ trước đây, quét trên toàn bộ phản hồi.
    raw = detail.text
    for leaked in ("WF-000001", "rule_id", "duplicate_confirmed", "SOP-DUP-INTERNAL", "L3 lên L4"):
        assert leaked not in raw, f"vẫn lộ {leaked!r} ra cổng khách hàng"


@pytest.mark.asyncio
async def test_verify_otp_returns_15_minute_session(client):
    response = await client.post(
        "/api/v1/auth/verify",
        json={"phone_number": "0901234567", "otp": "482910"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["authenticated_user_id"] == "cus_882"
    assert body["session_token"]
    assert body["expires_at"].endswith("Z")


@pytest.mark.asyncio
async def test_create_complaint_requires_valid_session_and_reason(client, monkeypatch):
    complaint = {
        "category": "tru_tien_hai_lan",
        "reason_code": "trung_2_lan_cung_don",
        "tx_id": "GD-3003",
    }
    response = await client.post("/api/v1/complaints", json=complaint)
    assert response.status_code == 401

    auth_response = await client.post(
        "/api/v1/auth/verify",
        json={"phone_number": "0901234567", "otp": "482910"},
    )
    token = auth_response.json()["session_token"]
    response = await client.post(
        "/api/v1/complaints",
        json=complaint,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["state"] == "NEW"

    ticket_id = response.json()["ticket_id"]
    from src.agents.graph import agent
    from src.services.state_machine import ticket_repo

    async def finish_investigation(ticket):
        return {**ticket, "state": "PENDING_HUMAN_REVIEW"}

    monkeypatch.setattr(agent, "ainvoke", finish_investigation)
    dispatch = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})

    assert dispatch.status_code == 200
    stored = ticket_repo.get_ticket(ticket_id)
    assert stored is not None
    assert stored["tx_id"] == "GD-3003"
    assert stored["account_id"] == "acc_882"
    with SessionLocal() as db:
        persistent = db.get(Ticket, ticket_id)
        assert persistent is not None
        assert persistent.state == "PENDING_HUMAN_REVIEW"

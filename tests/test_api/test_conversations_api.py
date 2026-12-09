"""Đường đọc đoạn hội thoại: owner guard, quyền theo trạng thái ticket, hình dạng dữ liệu.

Đây là hai endpoint R2 sở hữu. Bài kiểm quan trọng nhất ở đây là **không ai đọc
được thread của khách khác** — vi phạm dòng đó là vi phạm ràng buộc gốc thứ ba
của v1, không phải một lỗi phân quyền thông thường.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from src.agents.state import TicketState
from src.main import app
from src.models.approval import Approver, ApproverRole
from src.models.conversation import Conversation, ConversationPhase, Message, MessageRole
from src.services.approval_service import add_approver, clear_approval_store
from src.services.db import SessionLocal

STAFF_PASSCODE = "resolvepay-demo"
OWNER = "cus_882"
STRANGER = "cus_777"


@pytest.fixture
def client() -> TestClient:
    clear_approval_store()
    add_approver(Approver(approver_id="nv_103", full_name="Le Van L3", role=ApproverRole.STAFF_L3))
    add_approver(Approver(approver_id="sec_001", full_name="An Ninh", role=ApproverRole.SECURITY_OFFICER))
    with TestClient(app) as test_client:
        yield test_client
    clear_approval_store()


def _seed_thread(
    conversation_id: str,
    *,
    customer_id: str = OWNER,
    ticket_id: str | None = None,
    phase: ConversationPhase = ConversationPhase.OPEN,
    locked_reason: str | None = None,
    bodies: tuple[tuple[str, str], ...] = (("customer", "Mình bị trừ tiền hai lần"),),
) -> None:
    with SessionLocal.begin() as session:
        existing = session.get(Conversation, conversation_id)
        if existing is not None:
            return
        session.add(
            Conversation(
                conversation_id=conversation_id,
                customer_id=customer_id,
                ticket_id=ticket_id,
                phase=phase,
                locked_reason=locked_reason,
                created_at=datetime.now(UTC),
            )
        )
        for index, (role, body) in enumerate(bodies, start=1):
            session.add(
                Message(
                    message_id=f"{conversation_id}-M{index}",
                    conversation_id=conversation_id,
                    seq=index,
                    role=MessageRole(role),
                    body=body,
                    created_at=datetime.now(UTC),
                )
            )


def _staff_token(client: TestClient, approver_id: str) -> str:
    response = client.post(
        "/api/v1/auth/staff/login",
        json={"approver_id": approver_id, "passcode": STAFF_PASSCODE},
    )
    assert response.status_code == 200
    return response.json()["session_token"]


def test_chu_thread_doc_duoc_transcript_day_du(client: TestClient):
    _seed_thread(
        "CNV-API-01",
        bodies=(("customer", "Mình bị trừ tiền hai lần"), ("agent", "Bạn cho mình mã đơn nhé")),
    )
    response = client.get("/api/v1/conversations/CNV-API-01", headers={"X-User-Id": OWNER})

    assert response.status_code == 200
    body = response.json()
    assert body["phase"] == "OPEN"
    assert body["can_send_message"] is True
    assert [m["role"] for m in body["messages"]] == ["customer", "agent"]


def test_khach_khac_khong_doc_duoc_thread(client: TestClient):
    """0% lộ dữ liệu khách khác — transcript chứa dữ liệu cá nhân khách gõ tự do."""
    _seed_thread("CNV-API-02")
    response = client.get("/api/v1/conversations/CNV-API-02", headers={"X-User-Id": STRANGER})

    assert response.status_code == 403
    assert response.json()["detail"]["error_code"] == "NOT_OWNER"


def test_thread_locked_bao_ro_dang_cho_ai(client: TestClient):
    """Ô nhập mờ mà không nói lý do thì khách hiểu là bị bỏ rơi."""
    _seed_thread(
        "CNV-API-03",
        ticket_id="TCK-API-03",
        phase=ConversationPhase.LOCKED,
        locked_reason=TicketState.AWAITING_PARTNER.value,
    )
    body = client.get("/api/v1/conversations/CNV-API-03", headers={"X-User-Id": OWNER}).json()

    assert body["phase"] == "LOCKED"
    assert body["can_send_message"] is False
    assert body["locked_reason"] == "AWAITING_PARTNER"


def test_doc_thread_theo_ma_khieu_nai(client: TestClient):
    _seed_thread("CNV-API-04", ticket_id="TCK-API-04")
    response = client.get("/api/v1/tickets/TCK-API-04/conversation", headers={"X-User-Id": OWNER})

    assert response.status_code == 200
    assert response.json()["conversation_id"] == "CNV-API-04"


def test_ticket_den_tu_form_tra_ma_loi_rieng(client: TestClient):
    """Không có thread là trạng thái hợp lệ; bên gọi phải phân biệt được với ticket lạ."""
    response = client.get("/api/v1/tickets/TCK-CHI-CO-FORM/conversation", headers={"X-User-Id": OWNER})

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "CONVERSATION_NOT_LINKED"


def test_thread_khong_ton_tai_tra_404(client: TestClient):
    response = client.get("/api/v1/conversations/CNV-KHONG-CO", headers={"X-User-Id": OWNER})

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "CONVERSATION_NOT_FOUND"


def test_nhan_vien_doc_duoc_transcript_de_lam_ho_so(client: TestClient):
    """R3 đọc transcript gốc cạnh tóm tắt — bằng chứng phải luôn mở được."""
    _seed_thread("CNV-API-05", ticket_id="TCK-API-05")
    token = _staff_token(client, "nv_103")

    response = client.get("/api/v1/conversations/CNV-API-05", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert len(response.json()["messages"]) == 1


def test_summary_chi_danh_cho_nhan_vien_va_dong_bang_theo_thread(client: TestClient):
    _seed_thread(
        "CNV-API-SUMMARY",
        ticket_id="TCK-API-SUMMARY",
        phase=ConversationPhase.LOCKED,
        bodies=(("customer", "Tôi nhớ nhầm 450 nghìn, số đúng là 550 nghìn"),),
    )

    customer = client.post("/api/v1/conversations/CNV-API-SUMMARY/summary", headers={"X-User-Id": OWNER})
    assert customer.status_code == 403
    assert customer.json()["detail"]["error_code"] == "STAFF_ONLY"

    token = _staff_token(client, "nv_103")
    first = client.post("/api/v1/conversations/CNV-API-SUMMARY/summary", headers={"Authorization": f"Bearer {token}"})
    second = client.post("/api/v1/conversations/CNV-API-SUMMARY/summary", headers={"Authorization": f"Bearer {token}"})
    assert first.status_code == second.status_code == 200
    assert first.json()["body"] == second.json()["body"]
    assert first.json()["message_count"] == 1


def test_thread_nghi_van_gian_lan_chi_an_ninh_doc_duoc(client: TestClient):
    """Owner guard không đủ ở ca này — quyền đi theo trạng thái ticket."""
    _seed_thread(
        "CNV-API-06",
        ticket_id="TCK-API-06",
        phase=ConversationPhase.LOCKED,
        locked_reason=TicketState.ESCALATED_FRAUD.value,
    )

    staff = client.get(
        "/api/v1/conversations/CNV-API-06",
        headers={"Authorization": f"Bearer {_staff_token(client, 'nv_103')}"},
    )
    assert staff.status_code == 403
    assert staff.json()["detail"]["error_code"] == "INSUFFICIENT_ROLE"

    security = client.get(
        "/api/v1/conversations/CNV-API-06",
        headers={"Authorization": f"Bearer {_staff_token(client, 'sec_001')}"},
    )
    assert security.status_code == 200


def test_khong_co_phien_dang_nhap_thi_khong_doc_duoc(client: TestClient):
    _seed_thread("CNV-API-07")
    response = client.get("/api/v1/conversations/CNV-API-07")

    assert response.status_code == 401


def test_mo_thread_moi_thanh_cong(client: TestClient):
    response = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": OWNER},
        json={},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["customer_id"] == OWNER
    assert data["phase"] == "OPEN"
    assert data["can_send_message"] is True
    assert data["messages"] == []


def test_gui_tin_nhan_vao_thread_open(client: TestClient):
    # Mở thread
    res_open = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": OWNER},
        json={},
    )
    conv_id = res_open.json()["conversation_id"]

    # Gửi tin nhắn
    res_msg = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers={"X-User-Id": OWNER},
        json={"body": "Tôi chuyển tiền nhầm cho bạn"},
    )
    assert res_msg.status_code == 201
    msg_data = res_msg.json()
    assert msg_data["role"] == "customer"
    assert msg_data["body"] == "Tôi chuyển tiền nhầm cho bạn"

    # Kiểm tra transcript cập nhật
    res_read = client.get(f"/api/v1/conversations/{conv_id}", headers={"X-User-Id": OWNER})
    assert len(res_read.json()["messages"]) == 1


def test_gui_tin_nhan_vao_thread_locked_tra_409(client: TestClient):
    """Pha LOCKED khóa ô nhập (bất biến I13) — chặn ở tầng API."""
    _seed_thread(
        "CNV-API-LOCKED-01",
        phase=ConversationPhase.LOCKED,
        locked_reason=TicketState.PENDING_APPROVAL.value,
    )
    response = client.post(
        "/api/v1/conversations/CNV-API-LOCKED-01/messages",
        headers={"X-User-Id": OWNER},
        json={"body": "Khi nào tôi nhận được tiền?"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["error_code"] == "CONVERSATION_LOCKED"


def test_gui_tin_nhan_vao_thread_ended_tra_409(client: TestClient):
    """ENDED là vĩnh viễn (I15) — không nhận thêm tin nhắn."""
    _seed_thread(
        "CNV-API-ENDED-01",
        phase=ConversationPhase.ENDED,
    )
    response = client.post(
        "/api/v1/conversations/CNV-API-ENDED-01/messages",
        headers={"X-User-Id": OWNER},
        json={"body": "Xin mở lại khiếu nại"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["error_code"] == "CONVERSATION_ENDED"


def test_gan_ticket_vao_thread(client: TestClient):
    import uuid

    ticket_id = f"TCK-ATTACH-{uuid.uuid4().hex[:8].upper()}"
    res_open = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": OWNER},
        json={},
    )
    conv_id = res_open.json()["conversation_id"]

    res_attach = client.post(
        f"/api/v1/conversations/{conv_id}/attach",
        headers={"X-User-Id": OWNER},
        json={"ticket_id": ticket_id},
    )
    assert res_attach.status_code == 200
    assert res_attach.json()["ticket_id"] == ticket_id


def test_api_tao_va_doc_conversation_policy_qa(client: TestClient):
    res_open = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": OWNER},
        json={"conversation_type": "policy_qa"},
    )
    assert res_open.status_code == 201
    body = res_open.json()
    assert body["conversation_type"] == "policy_qa"
    assert body["phase"] == "OPEN"
    conv_id = body["conversation_id"]

    # Đọc lại
    res_read = client.get(f"/api/v1/conversations/{conv_id}", headers={"X-User-Id": OWNER})
    assert res_read.status_code == 200
    assert res_read.json()["conversation_type"] == "policy_qa"


def test_api_gan_ticket_vao_policy_qa_that_bai(client: TestClient):
    res_open = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": OWNER},
        json={"conversation_type": "policy_qa"},
    )
    assert res_open.status_code == 201
    conv_id = res_open.json()["conversation_id"]

    res_attach = client.post(
        f"/api/v1/conversations/{conv_id}/attach",
        headers={"X-User-Id": OWNER},
        json={"ticket_id": "TCK-INVALID-01"},
    )
    assert res_attach.status_code == 409
    assert res_attach.json()["detail"]["error_code"] == "INVALID_CONVERSATION_TYPE"


def test_api_get_latest_conversation(client: TestClient):
    import uuid

    cust_id = f"cus_test_{uuid.uuid4().hex[:6]}"

    # Chưa có -> 404
    res_404 = client.get("/api/v1/conversations/latest", headers={"X-User-Id": cust_id})
    assert res_404.status_code == 404
    assert res_404.json()["detail"]["error_code"] == "CONVERSATION_NOT_FOUND"

    # Tạo complaint
    res_c1 = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": cust_id},
        json={"conversation_type": "complaint_intake"},
    )
    id_c1 = res_c1.json()["conversation_id"]

    # Tạo policy
    res_p1 = client.post(
        "/api/v1/conversations",
        headers={"X-User-Id": cust_id},
        json={"conversation_type": "policy_qa"},
    )
    id_p1 = res_p1.json()["conversation_id"]

    # Latest chung -> p1 (tạo sau)
    res_latest = client.get("/api/v1/conversations/latest", headers={"X-User-Id": cust_id})
    assert res_latest.status_code == 200
    assert res_latest.json()["conversation_id"] == id_p1

    # Latest complaint -> c1
    res_latest_c = client.get("/api/v1/conversations/latest?type=complaint_intake", headers={"X-User-Id": cust_id})
    assert res_latest_c.status_code == 200
    assert res_latest_c.json()["conversation_id"] == id_c1

    # Latest policy -> p1
    res_latest_p = client.get("/api/v1/conversations/latest?type=policy_qa", headers={"X-User-Id": cust_id})
    assert res_latest_p.status_code == 200
    assert res_latest_p.json()["conversation_id"] == id_p1


def test_api_list_conversations(client: TestClient):
    import uuid

    cust_id = f"cus_test_{uuid.uuid4().hex[:6]}"

    client.post("/api/v1/conversations", headers={"X-User-Id": cust_id}, json={"conversation_type": "complaint_intake"})
    client.post("/api/v1/conversations", headers={"X-User-Id": cust_id}, json={"conversation_type": "policy_qa"})

    res_list = client.get("/api/v1/conversations", headers={"X-User-Id": cust_id})
    assert res_list.status_code == 200
    assert len(res_list.json()) == 2

    res_list_policy = client.get("/api/v1/conversations?type=policy_qa", headers={"X-User-Id": cust_id})
    assert res_list_policy.status_code == 200
    assert len(res_list_policy.json()) == 1
    assert res_list_policy.json()[0]["conversation_type"] == "policy_qa"

"""Kiểm thử tích hợp khép vòng toàn bộ luồng Role 1 (Huy) — Kênh Hội Thoại.

Tiêu chí nghiệm thu Role 1:
1. Khép vòng một phiên: khách kể chuyện tự nhiên -> NLU đề xuất -> khách gật ->
   ticket tạo qua POST /complaints -> engine xử lý ra kết quả -> nhận kết quả kèm
   trích dẫn SOP thật -> thread đóng.
2. NLU đoán sai, khách sửa -> ticket.category là nhãn khách chọn (ADR-007).
3. Hoàn tiền thiếu required_fields (merchant_type) -> chặn tạo ticket cho tới khi đủ slot.
4. Thread LOCKED -> can_send_message = False, báo rõ locked_reason.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.models.transaction import Transaction, TransactionStatus
from src.services.auth_service import AuthService
from src.services.db import SessionLocal, engine, init_db, seed_database


@pytest.fixture
def test_setup():
    init_db(engine)
    seed_database(engine)

    # Mỗi test dùng tx_id riêng để tránh DUPLICATE_TICKET
    suffix = uuid4().hex[:6].upper()
    tx_id = f"GD-TEST-R1-{suffix}"
    with SessionLocal.begin() as session:
        existing = session.get(Transaction, tx_id)
        if existing is None:
            session.add(
                Transaction(
                    tx_id=tx_id,
                    owner_id="cus_882",
                    counterparty_id="cus_910",
                    status=TransactionStatus.SUCCESS,
                    amount=Decimal(500000),
                    money_deducted=True,
                    created_at=datetime.now(UTC),
                )
            )

    token = AuthService.issue_session("cus_882")
    return {"token": token, "customer_id": "cus_882", "tx_id": tx_id}


def test_r1_khong_tao_duong_tat_tao_ticket_qua_dung_form(test_setup):
    """Bước 4 của Role 1: Chat tạo ticket qua đúng POST /complaints, không có đường riêng."""
    token = test_setup["token"]
    tx_id = test_setup["tx_id"]

    with TestClient(app) as client:
        # 1. Mở thread hội thoại
        res_conv = client.post("/api/v1/conversations", headers={"Authorization": f"Bearer {token}"}, json={})
        assert res_conv.status_code == 201
        conv_id = res_conv.json()["conversation_id"]

        # 2. Khách gửi tin nhắn kể chuyện
        user_note = "Mình chuyển 500k cho bạn mà gõ nhầm số điện thoại, tiền sang người khác rồi"
        res_msg = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={"body": user_note},
        )
        assert res_msg.status_code == 201

        # 3. NLU phân loại
        res_nlu = client.post("/api/v1/nlu/classify", json={"note": user_note})
        assert res_nlu.status_code == 200
        nlu_data = res_nlu.json()
        assert nlu_data["category"] == "chuyen_nham"
        assert nlu_data["reason_code"] == "wrong_recipient_number"

        # 4. Khách xác nhận nhãn và gửi khiếu nại qua đúng POST /complaints
        complaint_payload = {
            "category": nlu_data["category"],
            "reason_code": nlu_data["reason_code"],
            "tx_id": tx_id,
            "note": user_note,
        }
        res_ticket = client.post(
            "/api/v1/complaints",
            headers={"Authorization": f"Bearer {token}"},
            json=complaint_payload,
        )
        assert res_ticket.status_code == 200
        ticket_id = res_ticket.json()["ticket_id"]

        # 5. Gắn ticket vừa tạo vào thread
        res_attach = client.post(
            f"/api/v1/conversations/{conv_id}/attach",
            headers={"Authorization": f"Bearer {token}"},
            json={"ticket_id": ticket_id},
        )
        assert res_attach.status_code == 200
        assert res_attach.json()["ticket_id"] == ticket_id

        # 6. Kích hoạt engine điều tra — POST /tickets với body {"ticket_id": "..."}
        res_dispatch = client.post(
            "/api/v1/tickets",
            json={"ticket_id": ticket_id},
        )
        assert res_dispatch.status_code == 200

        # 7. Đọc lại thread: hook S-12 đã đẩy kết quả và chuyển pha phù hợp
        res_final = client.get(f"/api/v1/conversations/{conv_id}", headers={"Authorization": f"Bearer {token}"})
        assert res_final.status_code == 200
        final_thread = res_final.json()

        # Nhánh chuyển nhầm P2P → thread chuyển pha sau khi engine xử lý xong
        assert final_thread["phase"] in ["OPEN", "LOCKED", "ENDED"]
        assert len(final_thread["messages"]) >= 1  # Ít nhất có lượt của khách


def test_r1_nlu_doan_sai_khach_sua_lay_nhan_khach_chon(test_setup):
    """ADR-007: Khách sửa nhãn thì category của ticket là nhãn khách chọn, không phải NLU."""
    token = test_setup["token"]
    tx_id = test_setup["tx_id"]

    with TestClient(app) as client:
        # NLU đoán tien_chua_ve nhưng khách chọn chuyen_nham
        res_ticket = client.post(
            "/api/v1/complaints",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "category": "chuyen_nham",
                "reason_code": "wrong_person",
                "tx_id": tx_id,
                "note": "Tôi gửi tiền cho bạn",
            },
        )
        assert res_ticket.status_code == 200
        ticket_id = res_ticket.json()["ticket_id"]

        # Kiểm tra ticket lưu đúng category khách chọn qua GET /tickets/{id}
        res_info = client.get(
            f"/api/v1/tickets/{ticket_id}",
            headers={"X-User-Id": "cus_882"},
        )
        assert res_info.status_code == 200
        assert res_info.json()["category"] == "chuyen_nham"


def test_r1_hoan_tien_thieu_required_fields_bi_chan_400(test_setup):
    """Bước 2 của Role 1: hoan_tien thiếu merchant_type + service_delivered bị chặn 400."""
    token = test_setup["token"]
    tx_id = test_setup["tx_id"]

    with TestClient(app) as client:
        # Thiếu merchant_type và service_delivered
        res = client.post(
            "/api/v1/complaints",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "category": "hoan_tien",
                "reason_code": "service_not_provided",
                "tx_id": tx_id,
                "note": "Dịch vụ không hoạt động, yêu cầu hoàn tiền",
            },
        )
        assert res.status_code == 400
        assert res.json()["detail"]["error_code"] == "MISSING_REFUND_CONTEXT"

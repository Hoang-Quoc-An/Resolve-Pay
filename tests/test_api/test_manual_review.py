"""Hàng chờ xem xét thủ công S8 và lối ra cho ca không sinh đề xuất.

Trước đây ticket ở `PENDING_HUMAN_REVIEW` không xuất hiện ở bất kỳ màn hình nào
của nhân viên và cũng không có cách nào rời khỏi trạng thái đó qua API.
"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from src.agents.state import TicketState
from src.main import app
from src.models.approval import Approver, ApproverRole
from src.models.customer import Customer
from src.models.ticket import Ticket
from src.services.approval_service import add_approver, clear_approval_store
from src.services.db import SessionLocal, engine, init_db
from src.services.state_machine import ticket_repo
from src.services.ticket_query import NEEDS_HUMAN_STATES

PASSCODE = "resolvepay-demo"


@pytest.fixture
def client() -> TestClient:
    init_db(engine)
    clear_approval_store()
    add_approver(Approver(approver_id="nv_103", full_name="Le Van L3", role=ApproverRole.STAFF_L3))
    add_approver(Approver(approver_id="nv_sec", full_name="An Ninh", role=ApproverRole.SECURITY_OFFICER))
    ticket_repo.clear()
    with TestClient(app) as test_client:
        yield test_client
    clear_approval_store()
    ticket_repo.clear()


def _token(client: TestClient, approver_id: str = "nv_103") -> str:
    response = client.post("/api/v1/auth/staff/login", json={"approver_id": approver_id, "passcode": PASSCODE})
    assert response.status_code == 200
    return response.json()["session_token"]


def _make_ticket(ticket_id: str, state: str, *, customer_id: str = "cus_882") -> None:
    now = datetime.now(UTC)
    with SessionLocal.begin() as db:
        if db.get(Customer, customer_id) is None:
            db.add(
                Customer(
                    customer_id=customer_id,
                    phone_number=f"09{customer_id[-8:]:0>8}",
                    full_name="Khách Kiểm Thử",
                    kyc_status="verified",
                    created_at=now,
                )
            )
        db.merge(
            Ticket(
                ticket_id=ticket_id,
                customer_id=customer_id,
                tx_id="GD-3003",
                category="tru_tien_hai_lan",
                reason_code="other",
                form_data={"otp_verified": True, "account_id": "acc_882", "note": ""},
                classification="can_nhan_vien_xem_xet",
                state=state,
                appeal_count=0,
                created_at=now,
                updated_at=now,
            )
        )
    ticket_repo.clear()


def test_all_four_escalation_states_appear_in_manual_review(client: TestClient):
    for index, state in enumerate(sorted(NEEDS_HUMAN_STATES)):
        _make_ticket(f"TCK-S8-{index}", state)

    body = client.get(
        "/api/v1/staff/complaints/manual-review",
        headers={"Authorization": f"Bearer {_token(client, 'nv_sec')}"},
    ).json()

    listed = {item["state"] for item in body["complaints"]}
    assert listed == set(NEEDS_HUMAN_STATES), f"S8 bỏ sót: {set(NEEDS_HUMAN_STATES) - listed}"


def test_fraud_cases_hidden_from_lower_tiers(client: TestClient):
    _make_ticket("TCK-FRAUD-1", TicketState.ESCALATED_FRAUD.value)
    _make_ticket("TCK-HUMAN-1", TicketState.PENDING_HUMAN_REVIEW.value)

    l3 = client.get(
        "/api/v1/staff/complaints/manual-review",
        headers={"Authorization": f"Bearer {_token(client, 'nv_103')}"},
    ).json()
    assert l3["can_see_fraud_cases"] is False
    assert "TCK-FRAUD-1" not in {item["ticket_id"] for item in l3["complaints"]}
    assert "TCK-HUMAN-1" in {item["ticket_id"] for item in l3["complaints"]}

    security = client.get(
        "/api/v1/staff/complaints/manual-review",
        headers={"Authorization": f"Bearer {_token(client, 'nv_sec')}"},
    ).json()
    assert "TCK-FRAUD-1" in {item["ticket_id"] for item in security["complaints"]}


def test_manual_review_requires_staff_session(client: TestClient):
    assert client.get("/api/v1/staff/complaints/manual-review").status_code == 401
    assert client.get("/api/v1/staff/complaints").status_code == 401


def test_no_action_closes_the_case_with_policy_basis(client: TestClient):
    _make_ticket("TCK-ACT-1", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-1/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={
            "action": "no_action",
            "note": "Giao dịch hợp lệ, không phát sinh hoàn tiền.",
            "clause_code": "SOP-DUP-INTERNAL",
        },
    )

    assert response.status_code == 200
    assert response.json()["state"] == "NO_ACTION_NEEDED"
    assert ticket_repo.get_ticket("TCK-ACT-1")["clause_code"] == "SOP-DUP-INTERNAL"


def test_escalate_fraud_hands_case_to_security(client: TestClient):
    _make_ticket("TCK-ACT-2", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-2/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={"action": "escalate_fraud", "note": "Dấu hiệu bất thường, chuyển an ninh."},
    )

    assert response.status_code == 200
    assert response.json()["state"] == "ESCALATED_FRAUD"


def test_action_invalid_for_current_state_is_rejected(client: TestClient):
    _make_ticket("TCK-ACT-3", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-3/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={"action": "retry_execution", "note": "không áp dụng được"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error_code"] == "ACTION_NOT_ALLOWED"


def test_reclassify_requires_category_and_reason(client: TestClient):
    _make_ticket("TCK-ACT-4", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-4/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={"action": "reclassify", "note": "thiếu thông tin phân loại"},
    )

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "MISSING_RECLASSIFICATION"


def test_reclassify_rejects_reason_not_belonging_to_category(client: TestClient):
    _make_ticket("TCK-ACT-5", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-5/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={
            "action": "reclassify",
            "note": "lý do không thuộc loại này",
            "category": "chuyen_nham",
            "reason_code": "trung_2_lan_cung_don",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "INVALID_REASON_CODE"


def test_ticket_not_in_manual_review_cannot_be_actioned(client: TestClient):
    _make_ticket("TCK-ACT-6", TicketState.PENDING_APPROVAL.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-6/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={"action": "no_action", "note": "không thuộc hàng chờ S8"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error_code"] == "NOT_IN_MANUAL_REVIEW"


def test_lower_tier_cannot_action_a_fraud_case(client: TestClient):
    _make_ticket("TCK-ACT-7", TicketState.ESCALATED_FRAUD.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-ACT-7/review",
        headers={"Authorization": f"Bearer {_token(client, 'nv_103')}"},
        json={"action": "close", "note": "cấp L3 không được đóng hồ sơ gian lận"},
    )

    assert response.status_code == 403
    assert response.json()["detail"]["error_code"] == "INSUFFICIENT_ROLE"


def test_every_manual_review_action_is_written_to_audit(client: TestClient):
    from src.services.logging_service import get_activity_logs

    _make_ticket("TCK-ACT-8", TicketState.PENDING_HUMAN_REVIEW.value)
    client.post(
        "/api/v1/staff/complaints/TCK-ACT-8/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={"action": "no_action", "note": "Đã đối chiếu, không phát sinh hoàn tiền."},
    )

    actions = [log.action for log in get_activity_logs("TCK-ACT-8")]
    assert "MANUAL_REVIEW_NO_ACTION" in actions
    actor = next(log.actor for log in get_activity_logs("TCK-ACT-8") if log.action.startswith("MANUAL_REVIEW"))
    assert actor == "nv_103"


def test_policy_citation_about_the_original_transaction_is_not_blocked(client: TestClient):
    """Trích dẫn chính sách nói giao dịch gốc thành công không được coi là vi phạm G1.

    Bản kiểm tra cũ cấm mọi chuỗi chứa 'thành công' và ném AssertionError, khiến
    khách nhận 500 và không xem được yêu cầu của mình.
    """
    _make_ticket("TCK-G1-OK", TicketState.NO_ACTION_NEEDED.value)
    with SessionLocal.begin() as db:
        record = db.get(Ticket, "TCK-G1-OK")
        record.clause_code = "SOP-TRANSFER-VALID"
    ticket_repo.clear()

    response = client.get("/api/v1/tickets/TCK-G1-OK", headers={"X-User-Id": "cus_882"})

    assert response.status_code == 200
    label = response.json()["state_label"]
    assert "đã hoàn tiền" not in label.lower()


def test_refund_claim_before_execution_is_replaced_not_served(client: TestClient):
    """Câu khẳng định đã hoàn tiền ở state chưa thực thi phải bị thay, không được lọt ra."""
    from src.api.tickets import _enforce_refund_guardrail

    safe = _enforce_refund_guardrail(
        "Đã hoàn tiền thành công về ví của quý khách.",
        TicketState.PENDING_APPROVAL.value,
        "TCK-G1-BAD",
    )

    assert "đã hoàn tiền" not in safe.lower()
    assert safe == "Yêu cầu của quý khách đang được xử lý."


def test_executed_state_may_state_the_refund_is_done(client: TestClient):
    from src.api.tickets import _enforce_refund_guardrail

    label = "Đã hoàn tiền thành công về ví của quý khách."
    assert _enforce_refund_guardrail(label, TicketState.EXECUTED.value, "TCK-G1-OK2") == label


def test_reclassified_ticket_can_re_enter_the_engine(client: TestClient):
    """Phân loại lại phải chạy được engine, không vỡ vì chuyển trạng thái trùng.

    Engine được gọi lại trên ticket đã ở INVESTIGATING; trước đây node xác thực
    luôn cố chuyển sang INVESTIGATING lần nữa và ném ValueError, khiến ca hợp lệ
    của khách bị đóng.
    """
    import asyncio

    from src.agents.nodes.decision_nodes import verify_identity_node

    result = asyncio.run(
        verify_identity_node(
            {
                "ticket_id": "TCK-REENTER",
                "state": "INVESTIGATING",
                "reason_code": "wrong_person",
                "form_data": {"otp_verified": True},
                "activity_logs": [],
            }
        )
    )

    assert result["state"] == "INVESTIGATING"


def test_reclassification_is_persisted_for_the_staff_list(client: TestClient):
    """Loại và lý do mới phải xuống SQL, nếu không danh sách vẫn hiện phân loại cũ."""
    _make_ticket("TCK-RECLASS-1", TicketState.PENDING_HUMAN_REVIEW.value)

    response = client.post(
        "/api/v1/staff/complaints/TCK-RECLASS-1/review",
        headers={"Authorization": f"Bearer {_token(client)}"},
        json={
            "action": "reclassify",
            "note": "Khách xác nhận là chuyển nhầm người nhận.",
            "category": "chuyen_nham",
            "reason_code": "wrong_person",
        },
    )
    assert response.status_code == 200

    with SessionLocal() as db:
        stored = db.get(Ticket, "TCK-RECLASS-1")
        assert stored.category == "chuyen_nham"
        assert stored.reason_code == "wrong_person"


def test_customer_message_never_leaks_technical_values(client: TestClient):
    """Câu chữ gửi khách không được chứa mã phân loại hay tên trạng thái kỹ thuật."""
    import asyncio

    from src.agents.nodes.response_node import generate_cskh_response_node

    result = asyncio.run(
        generate_cskh_response_node(
            {
                "ticket_id": "TCK-LEAK-01",
                "state": TicketState.NO_ACTION_NEEDED.value,
                "classification": "khong_du_can_cu",
                "activity_logs": [],
            }
        )
    )

    message = result["response_message"]
    assert "khong_du_can_cu" not in message
    assert "NO_ACTION_NEEDED" not in message
    assert "TCK-LEAK-01" in message

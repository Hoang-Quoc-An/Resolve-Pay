"""Kiểm thử toàn diện cho các yêu cầu Role 1 (R1) theo docs/phan-cong-nang-cap-tro-ly-ai-rag.md.

Các tiêu chí nghiệm thu:
1. Mở rộng conversation có trường mục đích/loại an toàn (complaint_intake hoặc policy_qa).
2. API/service tạo, đọc và resume conversation gần nhất của chính khách; không trả lịch sử của conversation khác.
3. Bảo đảm message append-only, thứ tự seq ổn định và owner guard cho mọi endpoint.
4. Với complaint_intake, giữ luật OPEN → LOCKED → ENDED; LOCKED/ENDED chặn ghi tin nhắn ở service, không chỉ UI.
5. Cung cấp hàm service cho R2/R4 để append customer/agent/system message trong cùng transaction; không gọi LLM trong R1.
6. Ticket chỉ gắn với tối đa một complaint conversation; policy conversation không gắn ticket.
7. EXECUTION_FAILED không kết thúc complaint conversation.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from src.agents.state import TicketState
from src.models.conversation import (
    Conversation,
    ConversationPhase,
    ConversationType,
    Message,
    MessageImmutableError,
    MessageRole,
)
from src.services import conversation_service as svc
from src.services.db import init_db, seed_database

CUSTOMER_A = "cus_882"
CUSTOMER_B = "cus_777"


@pytest.fixture
def db_factory(tmp_path, monkeypatch):
    """Database riêng cho từng test: hook S-12 mở session của chính nó."""
    engine = create_engine(f"sqlite:///{tmp_path / 'conversation_r1.db'}")
    init_db(engine)
    seed_database(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(svc, "SessionLocal", factory)
    return factory


@pytest.fixture
def session(db_factory):
    with db_factory() as session:
        yield session


# ---------------------------------------------------------------- 1. Phân loại conversation


def test_tao_conversation_mac_dinh_la_complaint_intake(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A)
    session.commit()

    saved = session.get(Conversation, cnv.conversation_id)
    assert saved is not None
    assert saved.conversation_type == ConversationType.COMPLAINT_INTAKE
    assert saved.phase == ConversationPhase.OPEN
    assert saved.ticket_id is None


def test_tao_conversation_policy_qa(session: Session):
    cnv = svc.create_conversation(
        session,
        customer_id=CUSTOMER_A,
        conversation_type=ConversationType.POLICY_QA,
    )
    session.commit()

    saved = session.get(Conversation, cnv.conversation_id)
    assert saved is not None
    assert saved.conversation_type == ConversationType.POLICY_QA
    assert saved.phase == ConversationPhase.OPEN


def test_policy_qa_khong_nhan_parent_ticket_id(session: Session):
    with pytest.raises(svc.InvalidConversationTypeError):
        svc.create_conversation(
            session,
            customer_id=CUSTOMER_A,
            conversation_type=ConversationType.POLICY_QA,
            parent_ticket_id="TCK-OLD-01",
        )


# ---------------------------------------------------------------- 2. Ràng buộc ticket chỉ gắn complaint_intake


def test_complaint_intake_gan_ticket_thanh_cong(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE)
    session.commit()

    svc.attach_ticket(session, cnv.conversation_id, "TCK-NEW-01")
    session.commit()

    saved = session.get(Conversation, cnv.conversation_id)
    assert saved.ticket_id == "TCK-NEW-01"


def test_policy_qa_khong_the_gan_ticket(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.POLICY_QA)
    session.commit()

    with pytest.raises(svc.InvalidConversationTypeError) as exc_info:
        svc.attach_ticket(session, cnv.conversation_id, "TCK-POLICY-01")
    assert exc_info.value.error_code == "INVALID_CONVERSATION_TYPE"


# ---------------------------------------------------------------- 3. Resume / get_latest_conversation & Customer Isolation


def test_resume_conversation_gan_nhat_theo_loai(session: Session):
    # Customer A tạo complaint conversation lúc 10:00
    svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE)
    session.commit()

    # Customer A tạo policy conversation lúc 10:05
    cnv_policy = svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.POLICY_QA)
    session.commit()

    # Customer A tạo thêm một complaint conversation mới hơn lúc 10:10
    cnv_complaint_2 = svc.create_conversation(
        session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE
    )
    session.commit()

    # Lấy latest chung (mới nhất bất kể loại)
    latest_any = svc.get_latest_conversation(session, customer_id=CUSTOMER_A)
    assert latest_any is not None
    assert latest_any.conversation_id == cnv_complaint_2.conversation_id

    # Lấy latest complaint_intake
    latest_complaint = svc.get_latest_conversation(
        session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE
    )
    assert latest_complaint is not None
    assert latest_complaint.conversation_id == cnv_complaint_2.conversation_id

    # Lấy latest policy_qa
    latest_policy = svc.get_latest_conversation(
        session, customer_id=CUSTOMER_A, conversation_type=ConversationType.POLICY_QA
    )
    assert latest_policy is not None
    assert latest_policy.conversation_id == cnv_policy.conversation_id


def test_customer_isolation_get_latest_khong_tra_cua_khach_khac(session: Session):
    cust_x = "cus_isol_x"
    cust_y = "cus_isol_y"

    # Customer X có conversation
    svc.create_conversation(session, customer_id=cust_x, conversation_type=ConversationType.COMPLAINT_INTAKE)
    session.commit()

    # Customer Y chưa có conversation nào
    latest_y = svc.get_latest_conversation(session, customer_id=cust_y)
    assert latest_y is None

    latest_y_policy = svc.get_latest_conversation(
        session, customer_id=cust_y, conversation_type=ConversationType.POLICY_QA
    )
    assert latest_y_policy is None


def test_list_conversations_loc_theo_customer_va_type(session: Session):
    cust_m = "cus_isol_m"
    cust_n = "cus_isol_n"

    svc.create_conversation(session, customer_id=cust_m, conversation_type=ConversationType.COMPLAINT_INTAKE)
    svc.create_conversation(session, customer_id=cust_m, conversation_type=ConversationType.POLICY_QA)
    svc.create_conversation(session, customer_id=cust_n, conversation_type=ConversationType.COMPLAINT_INTAKE)
    session.commit()

    list_m = svc.list_conversations(session, customer_id=cust_m)
    assert len(list_m) == 2
    assert all(c.customer_id == cust_m for c in list_m)

    list_m_policy = svc.list_conversations(session, customer_id=cust_m, conversation_type=ConversationType.POLICY_QA)
    assert len(list_m_policy) == 1
    assert list_m_policy[0].conversation_type == ConversationType.POLICY_QA


# ---------------------------------------------------------------- 4. Append message trong cùng transaction cho R2/R4


def test_append_message_trong_cung_transaction(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE)

    # R2 ghi message của khách và message của agent trong cùng 1 transaction
    svc.append_message(session, cnv.conversation_id, role=MessageRole.CUSTOMER, body="Tôi bị trừ tiền 2 lần")
    svc.append_message(session, cnv.conversation_id, role=MessageRole.AGENT, body="Tôi đã tìm thấy 2 giao dịch...")
    session.commit()

    messages = svc.list_messages(session, cnv.conversation_id)
    assert len(messages) == 2
    assert messages[0].seq == 1
    assert messages[0].role == MessageRole.CUSTOMER
    assert messages[1].seq == 2
    assert messages[1].role == MessageRole.AGENT


def test_append_system_message_voi_allow_system(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A)

    # Không cho phép gọi thường nếu không có cờ
    with pytest.raises(svc.ConversationError) as exc_info:
        svc.append_message(session, cnv.conversation_id, role=MessageRole.SYSTEM, body="Thông báo")
    assert exc_info.value.error_code == "SYSTEM_MESSAGE_NOT_ALLOWED"

    # Cho phép ghi system message nội bộ khi allow_system=True
    msg_sys = svc.append_message(
        session,
        cnv.conversation_id,
        role=MessageRole.SYSTEM,
        body="Yêu cầu khiếu nại đã được ghi nhận",
        allow_system=True,
    )
    session.commit()
    assert msg_sys.role == MessageRole.SYSTEM


# ---------------------------------------------------------------- 5. Append-only và bất biến message


def test_message_khong_the_update_hoac_delete_o_orm(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A)
    msg = svc.append_message(session, cnv.conversation_id, role=MessageRole.CUSTOMER, body="Gốc")
    session.commit()

    msg_to_edit = session.get(Message, msg.message_id)
    msg_to_edit.body = "Đã sửa"
    with pytest.raises(MessageImmutableError):
        session.flush()
    session.rollback()

    msg_to_delete = session.get(Message, msg.message_id)
    session.delete(msg_to_delete)
    with pytest.raises(MessageImmutableError):
        session.flush()
    session.rollback()


# ---------------------------------------------------------------- 6. Luật vòng đời OPEN → LOCKED → ENDED & EXECUTION_FAILED


def test_locked_va_ended_chan_ghi_tin_nhan(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A)
    cnv.phase = ConversationPhase.LOCKED
    session.commit()

    with pytest.raises(svc.ConversationLockedError):
        svc.append_message(session, cnv.conversation_id, role=MessageRole.CUSTOMER, body="Gửi khi đang khóa")

    cnv.phase = ConversationPhase.ENDED
    session.commit()

    with pytest.raises(svc.ConversationEndedError):
        svc.append_message(session, cnv.conversation_id, role=MessageRole.CUSTOMER, body="Gửi khi đã kết thúc")


def test_execution_failed_khong_ket_thuc_complaint_conversation(session: Session):
    cnv = svc.create_conversation(session, customer_id=CUSTOMER_A, conversation_type=ConversationType.COMPLAINT_INTAKE)
    svc.attach_ticket(session, cnv.conversation_id, "TCK-FAIL-01")
    session.commit()

    # Khóa thread ở PENDING_APPROVAL
    svc.notify_ticket_state_change(
        "TCK-FAIL-01",
        {
            "ticket_id": "TCK-FAIL-01",
            "customer_id": CUSTOMER_A,
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": {"proposal_id": "RP-TEST-01", "amount": 500000},
        },
    )

    # Sau đó gặp lỗi EXECUTION_FAILED
    svc.notify_ticket_state_change(
        "TCK-FAIL-01",
        {
            "ticket_id": "TCK-FAIL-01",
            "customer_id": CUSTOMER_A,
            "state": TicketState.EXECUTION_FAILED.value,
        },
    )

    session.expire_all()
    updated = session.get(Conversation, cnv.conversation_id)
    assert updated.phase == ConversationPhase.LOCKED
    assert updated.phase != ConversationPhase.ENDED

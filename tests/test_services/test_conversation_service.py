"""Nghiệm thu xương sống hội thoại (R2 · v3) — `docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md` §4.

Mỗi test tương ứng một dòng trong bảng nghiệm thu. Không test nào assert lên văn
bản do LLM sinh: bất biến I13 kiểm được bằng assertion vì nó là ràng buộc cấu
trúc, không phải một prompt.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.agents.nodes.response_node import build_cskh_response
from src.agents.state import TicketState
from src.models.conversation import (
    Conversation,
    ConversationPhase,
    Message,
    MessageImmutableError,
    MessageRole,
)
from src.services import conversation_service as svc
from src.services.db import init_db, seed_database

CUSTOMER = "cus_882"
OTHER_CUSTOMER = "cus_777"


@pytest.fixture
def db_factory(tmp_path, monkeypatch):
    """Database riêng cho từng test: hook S-12 mở session của chính nó."""
    engine = create_engine(f"sqlite:///{tmp_path / 'conversation.db'}")
    init_db(engine)
    seed_database(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(svc, "SessionLocal", factory)
    return factory


@pytest.fixture
def session(db_factory):
    with db_factory() as session:
        yield session


def _thread(session: Session, *, customer_id: str = CUSTOMER, ticket_id: str | None = None) -> Conversation:
    conversation = svc.create_conversation(session, customer_id=customer_id)
    if ticket_id:
        svc.attach_ticket(session, conversation.conversation_id, ticket_id)
    session.commit()
    return conversation


def _ticket(ticket_id: str, state: str, *, customer_id: str = CUSTOMER, **extra) -> dict:
    return {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "authenticated_user_id": customer_id,
        "state": state,
        "category": "tru_tien_hai_lan",
        **extra,
    }


# ---------------------------------------------------------------- bước 1: hai bảng


def test_thread_tao_truoc_ticket_va_gan_sau(session):
    """`ticket_id` nullable: thread sống độc lập cho tới khi ticket ra đời."""
    conversation = svc.create_conversation(session, customer_id=CUSTOMER)
    session.commit()
    assert conversation.ticket_id is None
    assert conversation.phase is ConversationPhase.OPEN

    svc.attach_ticket(session, conversation.conversation_id, "TCK-A")
    session.commit()
    assert session.get(Conversation, conversation.conversation_id).ticket_id == "TCK-A"


def test_mot_ticket_khong_the_co_thread_thu_hai(session):
    _thread(session, ticket_id="TCK-A")
    second = svc.create_conversation(session, customer_id=CUSTOMER)
    session.commit()

    with pytest.raises(svc.TicketAlreadyLinkedError):
        svc.attach_ticket(session, second.conversation_id, "TCK-A")


def test_rang_buoc_unique_ticket_id_song_o_tang_db(db_factory):
    """Chặn ở service là chưa đủ — bảng phải tự từ chối thread thứ hai."""
    with db_factory() as session:
        for index in (1, 2):
            session.add(
                Conversation(
                    conversation_id=f"CNV-DUP-{index}",
                    customer_id=CUSTOMER,
                    ticket_id="TCK-SAME",
                    phase=ConversationPhase.OPEN,
                    created_at=datetime.now(UTC),
                )
            )
        with pytest.raises(IntegrityError):
            session.commit()


def test_nhieu_thread_chua_gan_ticket_cung_ton_tai(db_factory):
    """`UNIQUE(ticket_id)` không được chặn các thread còn NULL."""
    with db_factory() as session:
        svc.create_conversation(session, customer_id=CUSTOMER)
        svc.create_conversation(session, customer_id=CUSTOMER)
        session.commit()
        assert session.scalar(select(Conversation.conversation_id).where(Conversation.ticket_id.is_(None)))


def test_message_khong_sua_duoc(session):
    conversation = _thread(session)
    message = svc.append_message(session, conversation.conversation_id, role=MessageRole.CUSTOMER, body="Cho mình hỏi")
    session.commit()

    message.body = "Nội dung đã bị sửa"
    with pytest.raises(MessageImmutableError):
        session.commit()
    session.rollback()


def test_message_khong_xoa_duoc(session):
    conversation = _thread(session)
    message = svc.append_message(session, conversation.conversation_id, role=MessageRole.CUSTOMER, body="Xin chào")
    session.commit()

    session.delete(message)
    with pytest.raises(MessageImmutableError):
        session.commit()
    session.rollback()


def test_r1_khong_tu_soan_duoc_message_he_thong(session):
    """Message hệ thống chỉ đến từ hook S-12 — seam giữa R1 và R2."""
    conversation = _thread(session)
    with pytest.raises(svc.ConversationError) as exc:
        svc.append_message(session, conversation.conversation_id, role=MessageRole.SYSTEM, body="Đã hoàn tiền")
    assert exc.value.error_code == "SYSTEM_MESSAGE_NOT_ALLOWED"


# ---------------------------------------------------------------- bước 2: ba pha


def test_ticket_cho_duyet_khoa_thread_va_chan_message(session):
    """Nghiệm thu: `PENDING_APPROVAL` → `LOCKED` → gửi message → `CONVERSATION_LOCKED`."""
    conversation = _thread(session, ticket_id="TCK-LOCK")
    svc.notify_ticket_state_change(
        "TCK-LOCK",
        _ticket("TCK-LOCK", TicketState.PENDING_APPROVAL.value, proposal={"proposal_id": "RP-1", "amount": 450000}),
    )

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.LOCKED
    assert stored.locked_reason == TicketState.PENDING_APPROVAL.value

    with pytest.raises(svc.ConversationLockedError) as exc:
        svc.append_message(
            session, conversation.conversation_id, role=MessageRole.CUSTOMER, body="Vậy tôi có được hoàn không?"
        )
    assert exc.value.error_code == "CONVERSATION_LOCKED"


def test_khep_vong_mot_phien_khong_qua_locked(session):
    """9/20 nhánh: `NO_ACTION_NEEDED` ngay trong phiên → `OPEN` đi thẳng `ENDED`."""
    conversation = _thread(session, ticket_id="TCK-NOACT")
    svc.notify_ticket_state_change(
        "TCK-NOACT",
        _ticket(
            "TCK-NOACT",
            TicketState.NO_ACTION_NEEDED.value,
            classification="tranh_chap_dan_su",
            clause_code="SOP-TRUNGGIAN-KHONGTHUHOI",
            tx_id="GD-3001",
        ),
    )

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.ENDED
    assert stored.ended_at is not None
    assert stored.locked_reason is None

    messages = svc.list_messages(session, conversation.conversation_id)
    assert messages[-1].role is MessageRole.SYSTEM
    assert messages[-1].ticket_state == TicketState.NO_ACTION_NEEDED.value


def test_execution_failed_giu_thread_locked(session):
    """NGOẠI LỆ DUY NHẤT — `EXECUTION_FAILED` thuộc SETTLED_STATES nhưng không đóng thread."""
    conversation = _thread(session, ticket_id="TCK-EF")
    svc.notify_ticket_state_change(
        "TCK-EF",
        _ticket("TCK-EF", TicketState.PENDING_APPROVAL.value, proposal={"proposal_id": "RP-2", "amount": 800000}),
    )
    svc.notify_ticket_state_change("TCK-EF", _ticket("TCK-EF", TicketState.EXECUTION_FAILED.value))

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.LOCKED
    assert stored.locked_reason == TicketState.EXECUTION_FAILED.value
    assert stored.ended_at is None

    states = [m.ticket_state for m in svc.list_messages(session, conversation.conversation_id)]
    assert TicketState.EXECUTION_FAILED.value not in states, (
        "Không có câu chữ nào cho lỗi ghi sổ; câu mặc định sẽ báo sai là đã xử lý xong"
    )


def test_ended_la_vinh_vien(session):
    """I15 — không có transition nào ra khỏi `ENDED`, kể cả từ hook."""
    conversation = _thread(session, ticket_id="TCK-END")
    svc.notify_ticket_state_change("TCK-END", _ticket("TCK-END", TicketState.NO_ACTION_NEEDED.value))
    svc.notify_ticket_state_change("TCK-END", _ticket("TCK-END", TicketState.PENDING_APPROVAL.value))

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.ENDED

    with pytest.raises(svc.ConversationEndedError):
        svc.append_message(session, conversation.conversation_id, role=MessageRole.CUSTOMER, body="Cho mình hỏi thêm")


def test_ticket_tro_lai_trang_thai_cho_sau_khi_thread_dong_thi_keu_len(session, caplog):
    """Khiếu nại lại dùng lại ticket cũ trong khi thread cũ đã đóng — không được hỏng im lặng."""
    conversation = _thread(session, ticket_id="TCK-REOPEN")
    svc.notify_ticket_state_change("TCK-REOPEN", _ticket("TCK-REOPEN", TicketState.REJECTED.value))

    with caplog.at_level("WARNING", logger=svc.logger.name):
        svc.notify_ticket_state_change("TCK-REOPEN", _ticket("TCK-REOPEN", TicketState.PENDING_APPROVAL.value))

    session.expire_all()
    assert session.get(Conversation, conversation.conversation_id).phase is ConversationPhase.ENDED
    assert any("đã ENDED" in record.message for record in caplog.records)


def test_chuyen_pha_bam_target_state_khong_bam_rule_id(session):
    """Bốn nhánh chờ khác nhau đi cùng một đường; khác nhau chỉ ở `locked_reason`."""
    for index, state in enumerate(
        [
            TicketState.AWAITING_PARTNER.value,
            TicketState.AWAITING_MERCHANT.value,
            TicketState.PENDING_HUMAN_REVIEW.value,
            TicketState.ESCALATED_FRAUD.value,
        ]
    ):
        ticket_id = f"TCK-W{index}"
        conversation = _thread(session, ticket_id=ticket_id)
        svc.notify_ticket_state_change(ticket_id, _ticket(ticket_id, state, rule_id="KHONG-DUOC-DOC"))
        session.expire_all()
        stored = session.get(Conversation, conversation.conversation_id)
        assert stored.phase is ConversationPhase.LOCKED
        assert stored.locked_reason == state


def test_trang_thai_trung_gian_khong_dung_toi_thread(session):
    """`INVESTIGATING` / `APPROVED` / `EXECUTING` không đổi pha và không đẩy message."""
    conversation = _thread(session, ticket_id="TCK-MID")
    for state in (TicketState.INVESTIGATING.value, TicketState.APPROVED.value, TicketState.EXECUTING.value):
        svc.notify_ticket_state_change("TCK-MID", _ticket("TCK-MID", state))

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.OPEN
    assert svc.list_messages(session, conversation.conversation_id) == []


# ---------------------------------------------------------------- bước 3: hook S-12


def test_engine_chay_lai_khong_de_message_trung(session):
    """Idempotency: một `(ticket_id, target_state)` sinh đúng một message."""
    conversation = _thread(session, ticket_id="TCK-IDEM")
    ticket = _ticket("TCK-IDEM", TicketState.PENDING_APPROVAL.value, proposal={"proposal_id": "RP-9", "amount": 120000})
    for _ in range(3):
        svc.notify_ticket_state_change("TCK-IDEM", ticket)

    session.expire_all()
    system_messages = [m for m in svc.list_messages(session, conversation.conversation_id) if m.ticket_state]
    assert len(system_messages) == 1


def test_ticket_den_tu_form_khong_co_thread_thi_khong_day(session):
    """Ticket không có thread là trạng thái hợp lệ, không phải lỗi."""
    svc.notify_ticket_state_change("TCK-FORM-ONLY", _ticket("TCK-FORM-ONLY", TicketState.PENDING_APPROVAL.value))
    assert session.scalar(select(Conversation.conversation_id).where(Conversation.ticket_id == "TCK-FORM-ONLY")) is None


def test_day_nham_thread_cua_khach_khac_bi_chan_va_ghi_log(session):
    """Owner guard trên đường đẩy — đẩy nhầm thread là lộ dữ liệu khách khác."""
    from src.services.logging_service import get_activity_logs

    conversation = _thread(session, customer_id=OTHER_CUSTOMER, ticket_id="TCK-CROSS")
    svc.notify_ticket_state_change(
        "TCK-CROSS",
        _ticket("TCK-CROSS", TicketState.PENDING_APPROVAL.value, customer_id=CUSTOMER),
    )

    session.expire_all()
    stored = session.get(Conversation, conversation.conversation_id)
    assert stored.phase is ConversationPhase.OPEN
    assert svc.list_messages(session, conversation.conversation_id) == []
    assert any(log.action == "conversation_push_denied" for log in get_activity_logs("TCK-CROSS"))


def test_message_he_thong_lay_nguyen_van_tu_response_node(session):
    """Nội dung không được soạn mới ở tầng hội thoại — seam S-12."""
    conversation = _thread(session, ticket_id="TCK-WORD")
    ticket = _ticket(
        "TCK-WORD",
        TicketState.EXECUTED.value,
        proposal={"proposal_id": "RP-77", "amount": 1200000},
    )
    svc.notify_ticket_state_change("TCK-WORD", ticket)

    session.expire_all()
    body = svc.list_messages(session, conversation.conversation_id)[-1].body
    assert body == build_cskh_response(ticket)


def test_message_he_thong_la_luot_cuoi_truoc_khi_ended(session):
    conversation = _thread(session, ticket_id="TCK-ORDER")
    svc.append_message(session, conversation.conversation_id, role=MessageRole.CUSTOMER, body="Mình bị trừ hai lần")
    svc.append_message(session, conversation.conversation_id, role=MessageRole.AGENT, body="Bạn cho mình mã giao dịch")
    session.commit()
    svc.notify_ticket_state_change("TCK-ORDER", _ticket("TCK-ORDER", TicketState.REJECTED.value))

    session.expire_all()
    messages = svc.list_messages(session, conversation.conversation_id)
    assert [m.role for m in messages] == [MessageRole.CUSTOMER, MessageRole.AGENT, MessageRole.SYSTEM]
    assert [m.seq for m in messages] == [1, 2, 3]


# ---------------------------------------------------------------- câu chữ v3


def test_khach_duoc_hoan_va_khach_bi_tu_choi_khong_con_nhan_cung_mot_cau():
    """Thiếu sót fixture phơi ra: trước v3 cả hai rơi vào nhánh mặc định."""
    executed = build_cskh_response(
        {"ticket_id": "TCK-1", "state": TicketState.EXECUTED.value, "proposal": {"amount": 500000}}
    )
    rejected = build_cskh_response(
        {"ticket_id": "TCK-1", "state": TicketState.REJECTED.value, "clause_code": "SOP-REFUND-DADUOCCUNGCAP"}
    )
    assert executed != rejected
    assert "500,000" in executed
    assert "chưa đủ điều kiện" in rejected
    assert "xem xét lại" in rejected


def test_cau_chu_ket_qua_khong_lo_ten_trang_thai_ky_thuat():
    for state in (TicketState.EXECUTED.value, TicketState.REJECTED.value):
        message = build_cskh_response({"ticket_id": "TCK-2", "state": state, "proposal": {"amount": 1}})
        assert state not in message


def test_ket_qua_cuoi_thang_hon_ket_luan_dieu_tra():
    """Ticket đã hoàn tiền không được đọc thấy câu 'đang đối soát' của nhánh cũ."""
    message = build_cskh_response(
        {
            "ticket_id": "TCK-3",
            "state": TicketState.EXECUTED.value,
            "classification": "cho_doi_soat_doi_tac",
            "proposal": {"amount": 900000},
        }
    )
    assert "đối soát" not in message


def test_so_tien_trong_message_den_tu_proposal():
    """Guardrail G3 — 0% số liệu do LLM sinh."""
    message = build_cskh_response(
        {"ticket_id": "TCK-4", "state": TicketState.EXECUTED.value, "proposal": {"amount": 3200000}}
    )
    assert "3,200,000" in message


# ---------------------------------------------------------------- fixture & bền vững

FIXTURE = json.loads(Path("data/seed_conversations.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("ticket_state", ["EXECUTED", "REJECTED"])
def test_fixture_dung_dung_cau_chu_cua_response_node(ticket_state):
    """Fixture không được chứa câu chữ viết tay — R1 và R3 dựng UI trên nó."""
    for conversation in FIXTURE["conversations"]:
        for message in conversation["messages"]:
            if message["ticket_state"] != ticket_state:
                continue
            expected = build_cskh_response(
                {
                    "ticket_id": conversation["ticket_id"],
                    "state": ticket_state,
                    "proposal": {"amount": _fixture_amount(conversation)},
                    "clause_code": _fixture_clause(message["body"]),
                }
            )
            assert message["body"] == expected, f"{conversation['conversation_id']} lệch câu chữ của response_node"


def _fixture_amount(conversation: dict) -> float:
    """Số tiền đề xuất đọc ngược từ message chờ duyệt của chính thread đó."""
    for message in conversation["messages"]:
        if message["ticket_state"] == "PENDING_APPROVAL":
            digits = message["body"].split(" VNĐ")[0].split()[-1]
            return float(digits.replace(",", ""))
    return 0.0


def _fixture_clause(body: str) -> str | None:
    if "Căn cứ áp dụng: " not in body:
        return None
    return body.split("Căn cứ áp dụng: ")[1].split(".")[0]


def test_nap_fixture_khong_nhan_doi_transcript(db_factory):
    """Seed lại lần hai không được làm dài transcript — message là append-only.

    `seed_database` đã nạp fixture ở bước dựng database của bộ test, nên lần gọi
    thứ hai phải không thêm gì và tổng số dòng phải đúng bằng fixture.
    """
    again = svc.seed_conversations(db_factory.kw["bind"])
    assert again == {"conversations": 0, "messages": 0}

    with db_factory() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == FIXTURE["conversation_count"]
        assert session.scalar(select(func.count()).select_from(Message)) == FIXTURE["message_count"]


def test_thread_va_message_con_nguyen_sau_khi_khoi_dong_lai(tmp_path):
    """Nghiệm thu: khởi động lại tiến trình → thread và message còn nguyên."""
    database = tmp_path / "restart.db"
    engine = create_engine(f"sqlite:///{database}")
    init_db(engine)
    seed_database(engine)

    with Session(bind=engine) as session, session.begin():
        conversation = svc.create_conversation(session, customer_id=CUSTOMER)
        conversation_id = conversation.conversation_id
        svc.append_message(session, conversation_id, role=MessageRole.CUSTOMER, body="Mình cần tra soát")
    engine.dispose()

    reopened = create_engine(f"sqlite:///{database}")
    with Session(bind=reopened) as session:
        assert session.get(Conversation, conversation_id) is not None
        assert len(svc.list_messages(session, conversation_id)) == 1
    reopened.dispose()


def test_khong_co_transition_nao_ra_khoi_ended():
    """Bảng luật chuyển pha không được có đường ra khỏi `ENDED` (I15)."""
    assert svc.phase_for_ticket_state(None) is None
    assert svc.phase_for_ticket_state(TicketState.NEW.value) is None
    assert svc.phase_for_ticket_state(TicketState.EXECUTION_FAILED.value) is ConversationPhase.LOCKED
    assert svc.CLOSING_STATES.isdisjoint(svc.LOCKING_STATES)
    assert TicketState.EXECUTION_FAILED.value not in svc.CLOSING_STATES


def test_cac_trang_thai_dong_thread_bang_settled_states_tru_execution_failed():
    """Khớp `SETTLED_STATES` của TicketProgress.tsx, trừ đúng một ngoại lệ."""
    settled = {"RETURN_COMPLETED", "RECIPIENT_REJECTED", "NO_ACTION_NEEDED", "EXECUTED", "REJECTED", "CLOSED", "EXECUTION_FAILED"}
    assert svc.CLOSING_STATES == settled - {"EXECUTION_FAILED"}

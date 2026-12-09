"""Bóc tách slot, tìm ứng viên và luật chuyển bước của Agent tiếp nhận (R2).

Bài kiểm quan trọng nhất ở đây không phải là agent hiểu đúng câu tiếng Việt, mà
là **agent không tự bịa ra dữ liệu tài chính**: mọi `tx_id` và mọi con số đi vào
bản xác nhận cuối đều phải truy ngược được về một dòng trong bảng `transaction`
của chính khách đang đăng nhập.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session, sessionmaker

from src.models.conversation import Conversation, ConversationPhase
from src.models.intake_state import IntakeSession, IntakeState
from src.models.transaction import Transaction, TransactionStatus
from src.services import assistant_intake_service as intake
from src.services.db import init_db, seed_database

OWNER = "cus_882"
STRANGER = "cus_777"
#: Neo thời gian của fixture. Bám vào "hôm nay" thì cửa sổ khiếu nại 60 ngày sẽ
#: làm bộ test hỏng dần theo lịch chứ không theo thay đổi mã.
DAY = datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0) - timedelta(days=3)


def _row(tx_id: str, *, owner: str, amount: int, created_at: datetime, **overrides) -> dict:
    return {
        "tx_id": tx_id,
        "owner_id": owner,
        "counterparty_id": None,
        "status": TransactionStatus.SUCCESS,
        "amount": Decimal(amount),
        "merchant_id": overrides.get("merchant_id"),
        "reference_code": overrides.get("reference_code"),
        "money_deducted": True,
        "created_at": created_at,
    }


@pytest.fixture
def db(tmp_path) -> Session:
    """Database riêng cho từng test, có sẵn khách và giao dịch của cả hai bên."""
    engine = create_engine(f"sqlite:///{tmp_path / 'intake.db'}")
    init_db(engine)
    seed_database(engine)
    with engine.begin() as connection:
        connection.execute(
            insert(Transaction),
            [
                _row("GD-INTAKE-A", owner=OWNER, amount=880000, created_at=DAY, merchant_id="m_772"),
                _row("GD-INTAKE-B", owner=OWNER, amount=880000, created_at=DAY + timedelta(minutes=2)),
                _row("GD-INTAKE-C", owner=OWNER, amount=150000, created_at=DAY - timedelta(days=1)),
                _row("GD-INTAKE-FOREIGN", owner=STRANGER, amount=880000, created_at=DAY),
            ],
        )
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _thread(db: Session, conversation_id: str = "CNV-INTAKE", *, customer_id: str = OWNER) -> Conversation:
    conversation = Conversation(
        conversation_id=conversation_id,
        customer_id=customer_id,
        phase=ConversationPhase.OPEN,
        created_at=datetime.now(UTC),
    )
    db.add(conversation)
    db.flush()
    return conversation


def _intake(db: Session, conversation: Conversation, **fields) -> IntakeSession:
    session = IntakeSession(
        conversation_id=conversation.conversation_id,
        customer_id=conversation.customer_id,
        state=IntakeState.COLLECTING.value,
        slots=fields.pop("slots", {}),
        candidates=fields.pop("candidates", []),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        **fields,
    )
    db.add(session)
    db.flush()
    return session


# ---------------------------------------------------------------- bóc tách slot


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("bị trừ 880.000đ", 880000),
        ("mất 2 triệu", 2000000),
        ("chuyển 1tr5", 1500000),
        ("thanh toán 500k", 500000),
        ("trừ 3tr2 cho đơn hàng", 3200000),
    ],
)
def test_bóc_tách_số_tiền_theo_cách_viết_tiếng_việt(text, expected):
    assert intake.parse_amount(text) == expected


def test_năm_trong_ngày_tháng_không_bị_đọc_thành_số_tiền():
    """`2026` trong "4/8/2026" là năm. Đọc nhầm thành tiền là lọc mất đúng giao dịch."""
    assert intake.parse_amount("giao dịch ngày 4/8/2026") is None


def test_ngày_thiếu_năm_lấy_năm_gần_nhất_không_ở_tương_lai():
    assert intake.parse_date("giao dịch ngày 4/8", today=date(2026, 8, 25)) == date(2026, 8, 4)
    # Tháng Giêng mà nói "ngày 4/8" là đang nói tháng 8 năm ngoái.
    assert intake.parse_date("ngày 4/8", today=date(2026, 1, 10)) == date(2025, 8, 4)


def test_ngày_tương_đối_và_mã_giao_dịch():
    today = date(2026, 8, 25)
    assert intake.parse_date("hôm qua bị trừ tiền", today=today) == date(2026, 8, 24)
    assert intake.parse_tx_code("mã GD-4002-HOLD nhé") == "GD-4002-HOLD"
    assert intake.parse_recipient("chuyển cho 0901234567") == "0901234567"


def test_slot_không_tìm_thấy_thì_vắng_mặt_chứ_không_đoán():
    """Slot vắng mặt thành một câu hỏi; slot đoán sai đi thẳng vào bản xác nhận."""
    assert intake.extract_slots("ứng dụng lỗi").get("amount") is None
    assert "date" not in intake.extract_slots("tôi cần hỗ trợ")


def test_câu_đầy_đủ_cho_ra_cả_ngày_lẫn_số_tiền():
    slots = intake.extract_slots("giao dịch ngày 4/8 bị trừ tiền 2 lần 880.000đ")
    assert slots["date"].endswith("-08-04")
    assert slots["amount"] == 880000


# ---------------------------------------------------------------- tìm ứng viên


def test_ứng_viên_chỉ_đến_từ_ví_của_chính_khách(db: Session):
    """Giao dịch cùng ngày, cùng số tiền của khách khác không được lọt vào danh sách."""
    found = intake.find_candidates(db, customer_id=OWNER, slots={"date": DAY.date().isoformat(), "amount": 880000})

    ids = {item.tx_id for item in found.candidates}
    assert ids == {"GD-INTAKE-A", "GD-INTAKE-B"}
    assert "GD-INTAKE-FOREIGN" not in ids
    assert found.widened is False


def test_mã_giao_dịch_của_khách_khác_không_trả_về_và_không_lộ_sự_tồn_tại(db: Session):
    """Mã của người khác và mã không tồn tại phải đi chung một đường ra."""
    foreign = intake.find_candidates(db, customer_id=OWNER, slots={"tx_code": "GD-INTAKE-FOREIGN"})
    missing = intake.find_candidates(db, customer_id=OWNER, slots={"tx_code": "GD-KHONG-CO-THAT"})

    assert "GD-INTAKE-FOREIGN" not in {item.tx_id for item in foreign.candidates}
    # Cả hai đều rơi về cùng một nhánh "nới điều kiện", nên câu trả lời giống nhau.
    assert foreign.widened is True
    assert missing.widened is True


def test_không_khớp_mô_tả_thì_nới_ra_và_nói_rõ_là_đã_nới(db: Session):
    found = intake.find_candidates(db, customer_id=OWNER, slots={"amount": 999_999_999})

    assert found.widened is True
    assert found.candidates, "vẫn phải đưa giao dịch gần đây để khách chọn"


def test_khách_chưa_có_giao_dịch_nào_được_phân_biệt_với_không_khớp(db: Session):
    found = intake.find_candidates(db, customer_id="cus_910", slots={})

    assert found.owner_has_transactions is False
    assert found.candidates == []


def test_ứng_viên_không_mang_mã_khách_hàng_khác(db: Session):
    """Transcript và danh sách ứng viên đều là dữ liệu khách đọc được."""
    found = intake.find_candidates(db, customer_id=OWNER, slots={})

    for item in found.candidates:
        serialized = item.model_dump_json()
        assert "cus_" not in serialized


# ---------------------------------------------------------------- luật chuyển bước


def test_một_ứng_viên_vẫn_phải_hỏi_xác_nhận(db: Session):
    """Tự chọn hộ là cách gắn khiếu nại vào giao dịch khách chưa từng nhìn thấy."""
    conversation = _thread(db)
    session = _intake(db, conversation, category="tru_tien_hai_lan", reason_code="trung_2_lan_cung_don")
    session.slots = {"tx_code": "GD-INTAKE-A", "statements": ["giao dịch này bị trừ hai lần"]}

    step = intake._advance(db, session)

    assert session.state == IntakeState.SELECTING_TRANSACTION.value
    assert len(step.candidates) == 1
    assert step.question == intake.SELECT_ONE_QUESTION
    assert {action.kind for action in step.next_actions} == {"select_transaction", "other_problem"}


def test_hoan_tien_hỏi_đủ_field_bắt_buộc_của_bản_workflow_đang_chạy(db: Session):
    conversation = _thread(db)
    session = _intake(db, conversation, category="hoan_tien", reason_code="service_not_provided")
    session.slots = {"statements": ["tôi muốn hoàn tiền khóa học"], "tx_code": "GD-INTAKE-A"}

    first = intake._advance(db, session)
    assert session.state == IntakeState.COLLECTING.value
    assert first.question == intake.MERCHANT_TYPE_QUESTION

    session.slots = {**session.slots, "merchant_type": "hoc_phi"}
    second = intake._advance(db, session)
    assert second.question == intake.SERVICE_DELIVERED_QUESTION

    session.slots = {**session.slots, "service_delivered": False}
    third = intake._advance(db, session)
    assert session.state == IntakeState.SELECTING_TRANSACTION.value
    assert third.candidates


def test_other_problem_bắt_buộc_có_lời_khai_trước_khi_đi_tiếp(db: Session):
    """`other_problem` không có luồng tự động: lời khai là thứ duy nhất chuyên viên có."""
    conversation = _thread(db)
    session = _intake(db, conversation, category="other_problem", reason_code="manual_review")

    step = intake._advance(db, session)
    assert session.state == IntakeState.COLLECTING.value
    assert step.question == intake.NOTE_REQUIRED_MESSAGE

    session.slots = {"statements": ["ứng dụng báo lỗi lạ khi tôi mở ví buổi sáng"]}
    after = intake._advance(db, session)
    assert session.state == IntakeState.SELECTING_TRANSACTION.value
    assert after.candidates


def test_bản_xác_nhận_đọc_số_tiền_từ_db_chứ_không_từ_ảnh_chụp(db: Session):
    """G3: ảnh chụp cũ có thể sai; bảng `transaction` thì không."""
    conversation = _thread(db)
    session = _intake(
        db,
        conversation,
        category="tru_tien_hai_lan",
        reason_code="trung_2_lan_cung_don",
        selected_tx_id="GD-INTAKE-A",
        candidates=[{"tx_id": "GD-INTAKE-A", "amount": 1, "created_at": "", "status": "SUCCESS"}],
    )
    session.slots = {"statements": ["bị trừ hai lần"]}

    step = intake._advance(db, session)

    assert session.state == IntakeState.CONFIRMING.value
    assert step.confirmation is not None
    assert step.confirmation.amount == 880000
    assert step.confirmation.confirmation_token
    assert {action.kind for action in step.next_actions} == {
        "confirm",
        "change_transaction",
        "other_problem",
    }


def test_chọn_giao_dịch_ngoài_danh_sách_đã_hiển_thị_bị_từ_chối(db: Session):
    from src.models.schemas import IntakeActionRequest

    conversation = _thread(db)
    session = _intake(db, conversation, candidates=[{"tx_id": "GD-INTAKE-A"}])

    with pytest.raises(intake.IntakeCandidateError):
        intake._apply_action(
            db, conversation, session, IntakeActionRequest(kind="select_transaction", tx_id="GD-INTAKE-C")
        )


def test_chọn_giao_dịch_của_khách_khác_bị_từ_chối_dù_có_trong_ảnh_chụp(db: Session):
    """Ảnh chụp chỉ chứng minh khách đã nhìn thấy mã, không phải giấy phép truy cập."""
    from src.models.schemas import IntakeActionRequest

    conversation = _thread(db)
    session = _intake(db, conversation, candidates=[{"tx_id": "GD-INTAKE-FOREIGN"}])

    with pytest.raises(intake.IntakeCandidateError):
        intake._apply_action(
            db, conversation, session, IntakeActionRequest(kind="select_transaction", tx_id="GD-INTAKE-FOREIGN")
        )


def test_chọn_lại_giao_dịch_hủy_bản_xác_nhận_cũ(db: Session):
    """Token cũ còn sống nghĩa là còn một đường gửi bản tóm tắt khách đã bỏ."""
    from src.models.schemas import IntakeActionRequest

    conversation = _thread(db)
    session = _intake(db, conversation, selected_tx_id="GD-INTAKE-A", confirmation_token="token-cu")

    intake._apply_action(db, conversation, session, IntakeActionRequest(kind="change_transaction"))

    assert session.selected_tx_id is None
    assert session.confirmation_token is None


def test_lời_khai_chỉ_giữ_n_lượt_gần_nhất(db: Session):
    conversation = _thread(db)
    session = _intake(db, conversation)

    for index in range(intake.MAX_CONTEXT_TURNS + 5):
        intake._record_statement(session, f"lời khai số {index}")

    statements = session.slots["statements"]
    assert len(statements) == intake.MAX_CONTEXT_TURNS
    assert statements[-1] == f"lời khai số {intake.MAX_CONTEXT_TURNS + 4}"
    assert len(intake._note_from(session)) <= intake.NOTE_MAX_LENGTH

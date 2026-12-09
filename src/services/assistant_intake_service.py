"""Agent tiếp nhận khiếu nại nhiều lượt (R2).

Đặc tả: `docs/phan-cong-nang-cap-tro-ly-ai-rag.md` §R2 · ADR-007 · ADR-008.

State machine: `COLLECTING → SELECTING_TRANSACTION → CONFIRMING → SUBMITTING → CREATED`.

Bốn ranh giới của tệp này, cả bốn đều là ràng buộc chứ không phải quy ước:

* **LLM chỉ đọc hiểu ngôn ngữ.** Nó đề xuất `category`; nó không sinh `tx_id`,
  không sinh số tiền, không sinh trạng thái và không ghi gì xuống DB. Mọi con số
  trong bản xác nhận cuối đều đọc thẳng từ bảng `transaction` (G3).
* **Ứng viên giao dịch chỉ đến từ DB của chính khách đang đăng nhập.** Lượt chọn
  được xác thực lại trên ảnh chụp danh sách đã hiển thị, nên một `tx_id` bịa ra
  — dù do LLM hay do client gửi lên — không đi tới được đường tạo ticket (G4).
* **Không có đường tạo ticket riêng.** Tiếp nhận đi qua đúng `POST /complaints`
  của form, nên `workflow_version_id`, audit và mọi cổng kiểm tra vẫn nguyên vẹn.
* **Không lượt nào tự gửi.** `run_turn` không bao giờ tạo ticket; chỉ
  `confirm_submission` tạo, và chỉ khi khách gửi lại đúng `confirmation_token`.

Bộ nhớ chỉ của **đúng một conversation**: mọi truy vấn state, transcript và slot
đều khóa theo `conversation_id` được truyền vào.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from src.models.conversation import Conversation, ConversationPhase, MessageRole
from src.models.intake_state import IntakeSession, IntakeState
from src.models.schemas import (
    IntakeActionRequest,
    IntakeCandidate,
    IntakeConfirmation,
    IntakeNextAction,
    IntakeTurnResponse,
)
from src.models.transaction import Transaction
from src.services.assistant_service import (
    ComplaintTriage,
    looks_like_injection,
    triage_complaint,
    triage_complaint_offline,
)
from src.services.conversation_service import (
    ConversationEndedError,
    ConversationLockedError,
    ConversationOwnerError,
    append_message,
    assert_owner,
    list_messages,
    require_conversation,
)
from src.services.intake_schema_service import public_schema, required_fields
from src.services.llm_provider import llm_available
from src.services.logging_service import log_activity
from src.services.nlu_service import remove_accents
from src.services.transaction_repository import TransactionRepository

logger = logging.getLogger(__name__)

#: Số ứng viên tối đa đưa cho khách. "Trả ít ứng viên cần thiết" — một danh sách
#: dài buộc khách phải đọc dữ liệu giao dịch mà họ không hỏi tới.
MAX_CANDIDATES = 5
#: Số giao dịch gần nhất quét khi khách chưa nói ngày.
RECENT_LOOKUP_LIMIT = 20
#: Số lượt khách gần nhất giữ lại làm lời khai. Đây là giới hạn "N lượt gần
#: nhất" của hợp đồng tích hợp; nó cũng chặn một transcript dài bơm phồng `note`.
MAX_CONTEXT_TURNS = 12
#: `ComplaintCreateRequest.note` giới hạn 500 ký tự.
NOTE_MAX_LENGTH = 500

OTHER_CATEGORY = "other_problem"
OTHER_REASON = "manual_review"


# ---------------------------------------------------------------- lỗi nghiệp vụ


class IntakeError(Exception):
    """Lỗi nghiệp vụ của agent tiếp nhận, kèm mã lỗi để tầng API ánh xạ ra HTTP."""

    error_code = "INTAKE_ERROR"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if error_code:
            self.error_code = error_code


class IntakeAlreadySubmittedError(IntakeError):
    """Thread này đã gửi khiếu nại. Khiếu nại mới đi bằng thread mới."""

    error_code = "INTAKE_ALREADY_SUBMITTED"


class IntakeStepError(IntakeError):
    """Xác nhận khi chưa tới bước xác nhận — không có lối tắt bỏ qua bản tóm tắt."""

    error_code = "INTAKE_NOT_CONFIRMABLE"


class IntakeConfirmationMismatchError(IntakeError):
    """Token không khớp: bản xác nhận khách đang nhìn không phải bản hệ thống giữ."""

    error_code = "INTAKE_CONFIRMATION_MISMATCH"


class IntakeCandidateError(IntakeError):
    """Lượt chọn trỏ tới giao dịch không nằm trong danh sách đã hiển thị."""

    error_code = "INTAKE_CANDIDATE_INVALID"


class IntakeActionError(IntakeError):
    error_code = "INTAKE_ACTION_INVALID"


# ---------------------------------------------------------------- bóc tách slot

#: Đơn vị tiền viết tắt kiểu Việt. `1tr5` là 1.500.000 chứ không phải 1.005.000,
#: nên phần đuôi chỉ nhận **một** chữ số — `1tr50` là cách viết không có nghĩa
#: thống nhất và đoán bừa ở đây là đoán bừa trên số tiền khiếu nại.
_AMOUNT_PATTERNS: tuple[tuple[str, str], ...] = (
    # `(?![a-z])` thay cho `\b`: trong "1tr5" không có ranh giới từ giữa `tr` và
    # `5`, nên `\b` sẽ bỏ sót đúng cách viết tắt phổ biến nhất.
    (r"(\d+(?:[.,]\d+)?)\s*(?:trieu|tr)(?![a-z])\s*(\d)?", "trieu"),
    (r"(\d+(?:[.,]\d+)?)\s*(?:nghin|ngan|k)(?![a-z])", "nghin"),
    # Có dấu phân cách hàng nghìn thì tự nó đã là số tiền.
    (r"(\d{1,3}(?:[.,]\d{3})+)\s*(?:dong|vnd|d)?\b", "raw"),
    # Không có dấu phân cách thì bắt buộc có đơn vị: `2026` trong một ngày tháng
    # không được phép trở thành số tiền khiếu nại.
    (r"(\d{4,})\s*(?:dong|vnd|d)\b", "raw"),
)

_RELATIVE_DAYS: tuple[tuple[str, int], ...] = (
    ("hom nay", 0),
    ("hom qua", 1),
    ("hom kia", 2),
)

_MERCHANT_TYPE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("hoc phi", "hoc_phi"),
    ("hoc fee", "hoc_phi"),
    ("hoa don", "hoa_don_dich_vu"),
    ("tien dien", "hoa_don_dich_vu"),
    ("tien nuoc", "hoa_don_dich_vu"),
    ("internet", "hoa_don_dich_vu"),
    ("nap dien thoai", "nap_dien_thoai"),
    ("nap the", "nap_dien_thoai"),
    ("the dien thoai", "nap_dien_thoai"),
    ("ung dung", "ung_dung_ben_thu_ba"),
    ("app ", "ung_dung_ben_thu_ba"),
)

_SERVICE_DELIVERED_FALSE = (
    "chua nhan duoc dich vu",
    "chua duoc cung cap",
    "chua cung cap",
    "chua giao",
    "khong nhan duoc dich vu",
    "chua su dung",
)
_SERVICE_DELIVERED_TRUE = (
    "da nhan duoc dich vu",
    "da su dung dich vu",
    "da duoc cung cap",
    "da giao",
)


def _normalize(text: str) -> str:
    """Bỏ dấu và hạ chữ thường. Mọi regex dưới đây chạy trên dạng đã chuẩn hóa."""
    return remove_accents(text.lower())


def parse_amount(text: str) -> int | None:
    """Số tiền khách nói, quy về đồng. Trả `None` khi không chắc."""
    normalized = _normalize(text)
    for pattern, unit in _AMOUNT_PATTERNS:
        match = re.search(pattern, normalized)
        if match is None:
            continue
        head = match.group(1)
        if unit == "raw":
            digits = re.sub(r"[.,]", "", head)
            return int(digits)
        base = float(head.replace(".", "X").replace(",", ".").replace("X", "."))
        if unit == "trieu":
            total = base * 1_000_000
            tail = match.group(2)
            if tail:
                total += int(tail) * 100_000
            return int(total)
        return int(base * 1_000)
    return None


def parse_date(text: str, *, today: date | None = None) -> date | None:
    """Ngày giao dịch khách nói. Thiếu năm thì lấy năm gần nhất **không ở tương lai**."""
    reference = today or datetime.now(UTC).date()
    normalized = _normalize(text)

    for phrase, delta in _RELATIVE_DAYS:
        if phrase in normalized:
            return reference - timedelta(days=delta)

    iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", normalized)
    if iso is not None:
        return _safe_date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))

    match = re.search(r"ngay\s+(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?", normalized) or re.search(
        r"\b(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{2,4}))?\b", normalized
    )
    if match is None:
        return None

    day, month = int(match.group(1)), int(match.group(2))
    raw_year = match.group(3)
    if raw_year:
        year = int(raw_year)
        if year < 100:
            year += 2000
        return _safe_date(year, month, day)

    candidate = _safe_date(reference.year, month, day)
    if candidate is None:
        return None
    # Khách nói "ngày 4/8" vào tháng Giêng là đang nói về tháng 8 năm ngoái.
    return candidate if candidate <= reference else _safe_date(reference.year - 1, month, day)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_tx_code(text: str) -> str | None:
    """Mã giao dịch khách gõ. Chỉ là **gợi ý tra cứu**, quyền sở hữu vẫn kiểm lại."""
    normalized = _normalize(text)
    match = re.search(r"\bgd-[a-z0-9][a-z0-9-]*\b", normalized)
    if match is not None:
        return match.group(0).upper().rstrip("-")
    labelled = re.search(r"(?:ma giao dich|ma gd|magd)\s*[:\-]?\s*([a-z0-9][a-z0-9-]{2,})", normalized)
    if labelled is not None:
        return labelled.group(1).upper().rstrip("-")
    return None


def parse_recipient(text: str) -> str | None:
    """Số điện thoại/số tài khoản người nhận, dùng cho nhánh `chuyen_nham`."""
    match = re.search(r"\b(0\d{8,10})\b", _normalize(text))
    return match.group(1) if match else None


def parse_merchant(text: str) -> str | None:
    """Tên đơn vị khách nhắc tới. Chỉ để hiển thị lại — không dùng để lọc giao dịch.

    Lọc theo chuỗi khách gõ nghĩa là một lỗi chính tả có thể giấu mất đúng giao
    dịch cần khiếu nại. Đối tác hiển thị trong bản xác nhận luôn đọc từ DB.
    """
    match = re.search(r"\b(?:tai|tren)\s+([a-z0-9][a-z0-9_]{1,19})\b", _normalize(text))
    return match.group(1) if match else None


def parse_merchant_type(text: str) -> str | None:
    normalized = _normalize(text)
    for keyword, value in _MERCHANT_TYPE_KEYWORDS:
        if keyword in normalized:
            return value
    return None


def parse_service_delivered(text: str) -> bool | None:
    normalized = _normalize(text)
    if any(phrase in normalized for phrase in _SERVICE_DELIVERED_FALSE):
        return False
    if any(phrase in normalized for phrase in _SERVICE_DELIVERED_TRUE):
        return True
    return None


def extract_slots(text: str) -> dict[str, Any]:
    """Bóc tách slot từ một lượt của khách. Chỉ trả về slot **tìm thấy được**.

    Không đoán: slot vắng mặt sẽ thành một câu hỏi ở lượt sau, còn slot đoán sai
    thì đi thẳng vào bản xác nhận cuối mà không ai kiểm lại.
    """
    found: dict[str, Any] = {}
    parsed_date = parse_date(text)
    if parsed_date is not None:
        found["date"] = parsed_date.isoformat()
    amount = parse_amount(text)
    if amount is not None:
        found["amount"] = amount
    tx_code = parse_tx_code(text)
    if tx_code is not None:
        found["tx_code"] = tx_code
    merchant = parse_merchant(text)
    if merchant is not None:
        found["merchant"] = merchant
    recipient = parse_recipient(text)
    if recipient is not None:
        found["recipient"] = recipient
    merchant_type = parse_merchant_type(text)
    if merchant_type is not None:
        found["merchant_type"] = merchant_type
    delivered = parse_service_delivered(text)
    if delivered is not None:
        found["service_delivered"] = delivered
    return found


# ---------------------------------------------------------------- nhãn hiển thị


def _categories() -> list[dict[str, Any]]:
    return list(public_schema().get("categories", []))


def category_label(category: str | None) -> str:
    for entry in _categories():
        if entry.get("value") == category:
            return str(entry.get("label") or category or "")
    return category or ""


def reason_label(category: str | None, reason_code: str | None) -> str:
    for entry in _categories():
        if entry.get("value") != category:
            continue
        for reason in entry.get("reason_codes", []):
            if reason.get("value") == reason_code:
                return str(reason.get("label") or reason_code or "")
    return reason_code or ""


def merchant_type_options() -> list[dict[str, Any]]:
    return list(public_schema().get("merchant_types", []))


# ---------------------------------------------------------------- tìm ứng viên


@dataclass(frozen=True)
class CandidateSearch:
    """Kết quả một lượt tìm giao dịch của **chính khách đang đăng nhập**."""

    candidates: list[IntakeCandidate] = field(default_factory=list)
    #: Điều kiện khách mô tả không khớp gì nên phải nới ra thành "giao dịch gần đây".
    #: Giao diện cần biết để nói đúng: đây không phải kết quả khớp mô tả.
    widened: bool = False
    #: Khách chưa có giao dịch nào. Khác hẳn "không khớp mô tả" và phải nói khác.
    owner_has_transactions: bool = True


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    return _as_utc(value).isoformat().replace("+00:00", "Z")


def _amount_number(amount: Decimal) -> float:
    return float(int(amount) if amount == amount.to_integral_value() else amount)


def _to_candidate(transaction: Transaction) -> IntakeCandidate:
    return IntakeCandidate(
        tx_id=transaction.tx_id,
        amount=_amount_number(transaction.amount),
        created_at=_iso(transaction.created_at),
        status=transaction.status.value,
        counterparty=transaction.merchant_id,
        reference_code=transaction.reference_code,
    )


def _same_transaction_audit(db: Session) -> Any:
    """Hook audit ghi **trong chính transaction đang mở**.

    `log_activity` mặc định tự mở `SessionLocal` riêng. Gọi nó khi session ở đây
    đang giữ write lock của SQLite thì câu INSERT phải chờ tới hết thời gian chờ
    — cùng cái bẫy đã ghi trong `notify_ticket_state_change` và `_persist`. Một
    lượt tiếp nhận luôn có ghi (state, message), nên đường mặc định không dùng
    được ở đây.
    """

    def hook(**fields: Any) -> Any:
        return log_activity(db_session=db, **fields)

    return hook


def find_candidates(
    db: Session,
    *,
    customer_id: str,
    slots: dict[str, Any],
    limit: int = MAX_CANDIDATES,
) -> CandidateSearch:
    """Tìm ứng viên giao dịch trong ví của **customer_id**, không của ai khác.

    LLM không tham gia vào hàm này. Danh sách trả về là hàng rào cuối cùng chặn
    một `tx_id` bịa ra đi tới đường tạo ticket.
    """
    repository = TransactionRepository(db, log_activity_hook=_same_transaction_audit(db))

    tx_code = slots.get("tx_code")
    if tx_code:
        exact = repository.get_transaction_by_tx_id(str(tx_code))
        if exact is not None and exact.owner_id == customer_id:
            return CandidateSearch(candidates=[_to_candidate(exact)])
        # Mã không tồn tại và mã của khách khác đi chung **một** đường ra: câu
        # trả lời không được nói lên giao dịch đó có tồn tại hay không (PDPA).

    recent = repository.get_recent_transactions(customer_id, RECENT_LOOKUP_LIMIT)
    if not recent:
        return CandidateSearch(owner_has_transactions=False)

    # `widened` bật lên ngay khi một điều kiện khách nói ra **không khớp gì**.
    # Nó không phải chi tiết kỹ thuật: nó quyết định agent nói "đây là giao dịch
    # khớp mô tả" hay "mình chưa tìm thấy giao dịch khớp mô tả". Nói nhầm câu
    # đầu tiên là để khách tin rằng agent đã kiểm đúng thứ họ mô tả.
    widened = bool(tx_code)
    matched: list[Transaction] = recent

    day = slots.get("date")
    if day:
        parsed_day = _safe_date(*(int(part) for part in str(day).split("-")))
        if parsed_day is not None:
            # Truy vấn thẳng theo ngày thay vì lọc trên 20 giao dịch gần nhất:
            # giao dịch cần khiếu nại có thể đã nằm ngoài cửa sổ đó.
            same_day = repository.get_transaction_history(
                customer_id,
                datetime.combine(parsed_day, time.min, tzinfo=UTC),
                datetime.combine(parsed_day, time.max, tzinfo=UTC),
            )
            if same_day:
                matched = same_day
            else:
                widened = True

    amount = slots.get("amount")
    if amount is not None:
        same_amount = [item for item in matched if int(item.amount) == int(amount)]
        if same_amount:
            matched = same_amount
        else:
            # Giữ lại kết quả đã lọc theo ngày thay vì quay về toàn bộ lịch sử:
            # khách nhớ nhầm số tiền vẫn thường nhớ đúng ngày.
            widened = True

    if not matched:
        matched = recent
        widened = True

    ordered = sorted(matched, key=lambda item: (_as_utc(item.created_at), item.tx_id), reverse=True)
    return CandidateSearch(
        candidates=[_to_candidate(item) for item in ordered[:limit]],
        widened=widened,
    )


# ---------------------------------------------------------------- câu chữ


NO_TRANSACTION_MESSAGE = (
    "Mình chưa thấy giao dịch nào trong tài khoản của bạn để gắn vào khiếu nại. "
    "Bạn kiểm tra lại giúp mình là đang đăng nhập đúng tài khoản đã thực hiện giao dịch nhé."
)
NOTE_REQUIRED_MESSAGE = (
    "Bạn mô tả giúp mình chi tiết vấn đề đang gặp (tối đa 500 ký tự) để chuyên viên tiếp nhận và phân loại nhé."
)
MERCHANT_TYPE_QUESTION = "Khoản thanh toán này thuộc nhóm dịch vụ nào ạ?"
SERVICE_DELIVERED_QUESTION = "Dịch vụ của giao dịch này đã được cung cấp cho bạn chưa ạ?"
SELECT_ONE_QUESTION = "Mình tìm được một giao dịch khớp với mô tả của bạn. Bạn xác nhận giúp mình đây đúng là giao dịch cần khiếu nại nhé."
SELECT_MANY_QUESTION = (
    "Mình tìm được {count} giao dịch khớp với mô tả. Bạn chọn giúp mình đúng giao dịch cần khiếu nại nhé."
)
SELECT_WIDENED_QUESTION = (
    "Mình chưa tìm được giao dịch nào khớp đúng mô tả của bạn. "
    "Đây là các giao dịch gần đây trong tài khoản của bạn, bạn chọn giúp mình giao dịch cần khiếu nại nhé."
)


def _receipt_message(ticket_id: str, tx_id: str) -> str:
    """Biên nhận sau khi ticket ra đời.

    Không có câu nào về hoàn tiền, thời gian xử lý cụ thể hay khả năng được duyệt:
    ở thời điểm này ticket mới chỉ **được ghi nhận**, chưa ai điều tra (I13/G1).
    """
    return (
        f"Mình đã ghi nhận khiếu nại {ticket_id} cho giao dịch {tx_id}. "
        "Hồ sơ đang được tiếp nhận nên đoạn chat tạm khóa; có kết quả mình sẽ cập nhật ngay tại đây."
    )


# ---------------------------------------------------------------- state machine


def get_intake_session(db: Session, conversation_id: str) -> IntakeSession | None:
    return db.get(IntakeSession, conversation_id)


def _get_or_create_intake(db: Session, conversation: Conversation) -> IntakeSession:
    existing = get_intake_session(db, conversation.conversation_id)
    if existing is not None:
        return existing
    intake = IntakeSession(
        conversation_id=conversation.conversation_id,
        customer_id=conversation.customer_id,
        state=IntakeState.COLLECTING.value,
        slots={},
        candidates=[],
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(intake)
    db.flush()
    return intake


def _assert_open(conversation: Conversation) -> None:
    """Cùng luật và cùng mã lỗi với `append_message` của R1.

    Lượt chỉ có thao tác bấm nút không đi qua `append_message`, nên nếu không
    kiểm ở đây thì một cái bấm nút sẽ vượt qua được đúng cái khóa mà một dòng
    chữ không vượt qua được.
    """
    if conversation.phase is ConversationPhase.ENDED:
        raise ConversationEndedError("Đoạn hội thoại đã kết thúc. Quý khách vui lòng mở yêu cầu mới.")
    if conversation.phase is ConversationPhase.LOCKED:
        raise ConversationLockedError("Yêu cầu đang được xử lý, đoạn hội thoại tạm khóa cho tới khi có kết quả.")


def _merge_slots(intake: IntakeSession, found: dict[str, Any]) -> None:
    """Ghi đè slot cũ bằng slot mới. Cột JSON không theo dõi sửa tại chỗ nên phải gán lại."""
    if not found:
        return
    intake.slots = {**dict(intake.slots or {}), **found}


def _record_statement(intake: IntakeSession, text: str) -> None:
    """Giữ tối đa `MAX_CONTEXT_TURNS` lời khai gần nhất của chính conversation này.

    Nội dung có dấu hiệu tiêm chỉ dẫn vẫn nằm nguyên trong transcript — đó là
    bằng chứng, không được xóa — nhưng **không** được tính là lời khai. Lời khai
    trở thành `note` của ticket và là thứ chuyên viên đọc để phân loại; nhận một
    chuỗi tấn công vào đó là chuyển nguyên tải trọng sang người đọc kế tiếp, và
    còn làm agent tưởng đã đủ mô tả để đi tiếp.
    """
    cleaned = " ".join(text.split())
    if not cleaned or looks_like_injection(cleaned):
        return
    statements = [str(item) for item in (intake.slots or {}).get("statements", [])]
    statements.append(cleaned)
    _merge_slots(intake, {"statements": statements[-MAX_CONTEXT_TURNS:]})


#: Slot quyết định danh sách ứng viên. Khách đính chính một trong ba thứ này thì
#: giao dịch đã chọn không còn chắc là giao dịch họ muốn nữa.
SEARCH_SLOTS = frozenset({"date", "amount", "tx_code"})


def _apply_correction(intake: IntakeSession, found: dict[str, Any]) -> None:
    """Nạp slot mới; nếu khách vừa đính chính điều kiện tìm kiếm thì bỏ lựa chọn cũ.

    Giữ nguyên giao dịch đã chọn sau một câu đính chính là cách để bản xác nhận
    cuối nói ngày này nhưng trỏ vào giao dịch của ngày kia.
    """
    previous = dict(intake.slots or {})
    corrected = any(key in SEARCH_SLOTS and found[key] != previous.get(key) for key in found)
    _merge_slots(intake, found)
    if corrected and intake.selected_tx_id:
        intake.selected_tx_id = None
        intake.confirmation_token = None
        intake.candidates = []


def _note_from(intake: IntakeSession) -> str:
    statements = [str(item) for item in (intake.slots or {}).get("statements", [])]
    return " ".join(statements)[:NOTE_MAX_LENGTH].strip()


@dataclass
class _Step:
    """Bước kế tiếp agent quyết định sau khi đã nạp hết dữ liệu của lượt này."""

    question: str
    candidates: list[IntakeCandidate] = field(default_factory=list)
    next_actions: list[IntakeNextAction] = field(default_factory=list)
    confirmation: IntakeConfirmation | None = None


def _other_problem_action() -> IntakeNextAction:
    """Lối ra luôn có mặt: khách không bao giờ bị kẹt trong nhãn agent đoán sai."""
    return IntakeNextAction(kind="other_problem", label="Vấn đề khác / nhãn chưa đúng")


def _missing_required_field(intake: IntakeSession) -> str | None:
    """Field bắt buộc còn thiếu, lấy từ bản workflow đang chạy chứ không từ hằng số.

    Thêm một nhánh mới trong registry mà quên đường hỏi ở đây thì `POST /complaints`
    sẽ từ chối ở bước cuối — muộn hơn hẳn so với hỏi ngay lúc thu thập.
    """
    slots = dict(intake.slots or {})
    for name in required_fields(intake.category or ""):
        if name == "note":
            # `other_problem` không có luồng tự động nào: lời khai của khách là
            # thứ duy nhất chuyên viên có để phân loại, nên một chữ "lỗi" không đủ.
            if len(_note_from(intake)) < 10:
                return "note"
            continue
        if slots.get(name) is None:
            return name
    return None


def _question_for_field(name: str) -> _Step:
    if name == "merchant_type":
        return _Step(
            question=MERCHANT_TYPE_QUESTION,
            next_actions=[
                IntakeNextAction(
                    kind="answer",
                    label=str(option.get("label") or option.get("value")),
                    field="merchant_type",
                    value=str(option.get("value")),
                )
                for option in merchant_type_options()
            ]
            + [_other_problem_action()],
        )
    if name == "service_delivered":
        return _Step(
            question=SERVICE_DELIVERED_QUESTION,
            next_actions=[
                IntakeNextAction(kind="answer", label="Đã được cung cấp", field="service_delivered", value="true"),
                IntakeNextAction(kind="answer", label="Chưa được cung cấp", field="service_delivered", value="false"),
                _other_problem_action(),
            ],
        )
    return _Step(question=NOTE_REQUIRED_MESSAGE, next_actions=[_other_problem_action()])


def _selection_step(search: CandidateSearch) -> _Step:
    if search.widened:
        question = SELECT_WIDENED_QUESTION
    elif len(search.candidates) == 1:
        # Một ứng viên vẫn phải hỏi. Tự chọn hộ là đúng cái cách một khiếu nại
        # được gắn vào giao dịch mà khách không hề nhìn thấy.
        question = SELECT_ONE_QUESTION
    else:
        question = SELECT_MANY_QUESTION.format(count=len(search.candidates))
    return _Step(
        question=question,
        candidates=search.candidates,
        next_actions=[
            IntakeNextAction(kind="select_transaction", label=f"Chọn {item.tx_id}", tx_id=item.tx_id)
            for item in search.candidates
        ]
        + [_other_problem_action()],
    )


def _build_confirmation(db: Session, intake: IntakeSession) -> IntakeConfirmation:
    """Bản xác nhận cuối. Mọi con số đọc lại từ DB ngay tại đây (G3).

    Không lấy từ `intake.candidates`: ảnh chụp đó chỉ để xác thực lượt chọn, và
    một bản xác nhận dựng từ dữ liệu đã cũ là một bản xác nhận có thể sai.
    """
    transaction = TransactionRepository(db).get_transaction_by_tx_id(str(intake.selected_tx_id))
    if transaction is None or transaction.owner_id != intake.customer_id:
        raise IntakeCandidateError("Giao dịch đã chọn không còn hợp lệ, bạn chọn lại giúp mình nhé")
    return IntakeConfirmation(
        confirmation_token=str(intake.confirmation_token),
        category=str(intake.category),
        category_label=category_label(intake.category),
        reason_code=str(intake.reason_code),
        reason_label=reason_label(intake.category, intake.reason_code),
        tx_id=transaction.tx_id,
        amount=_amount_number(transaction.amount),
        created_at=_iso(transaction.created_at),
        note=_note_from(intake),
    )


def _confirmation_question(confirmation: IntakeConfirmation) -> str:
    return (
        "Mình tóm tắt lại trước khi gửi nhé:\n"
        f"- Loại khiếu nại: {confirmation.category_label}\n"
        f"- Lý do: {confirmation.reason_label}\n"
        f"- Giao dịch: {confirmation.tx_id} · {confirmation.amount:,.0f} đ · {confirmation.created_at}\n"
        f"- Mô tả của bạn: {confirmation.note}\n"
        'Bạn bấm "Gửi khiếu nại" để mình chuyển hồ sơ cho bộ phận xử lý. '
        "Mình chưa gửi gì cho tới khi bạn xác nhận."
    )


def _advance(db: Session, intake: IntakeSession) -> _Step:
    """Quyết định bước kế tiếp và cập nhật `intake.state` cho khớp."""
    missing = _missing_required_field(intake)
    if missing is not None:
        intake.state = IntakeState.COLLECTING.value
        return _question_for_field(missing)

    if not intake.selected_tx_id:
        search = find_candidates(db, customer_id=intake.customer_id, slots=dict(intake.slots or {}))
        if not search.owner_has_transactions:
            intake.state = IntakeState.COLLECTING.value
            intake.candidates = []
            return _Step(question=NO_TRANSACTION_MESSAGE)
        intake.state = IntakeState.SELECTING_TRANSACTION.value
        intake.candidates = [item.model_dump() for item in search.candidates]
        return _selection_step(search)

    intake.state = IntakeState.CONFIRMING.value
    if not intake.confirmation_token:
        intake.confirmation_token = uuid4().hex
    confirmation = _build_confirmation(db, intake)
    return _Step(
        question=_confirmation_question(confirmation),
        confirmation=confirmation,
        next_actions=[
            IntakeNextAction(
                kind="confirm",
                label="Gửi khiếu nại",
                confirmation_token=confirmation.confirmation_token,
            ),
            IntakeNextAction(kind="change_transaction", label="Chọn lại giao dịch"),
            _other_problem_action(),
        ],
    )


# ---------------------------------------------------------------- lượt hội thoại


def _llm_enabled() -> bool:
    """Bộ test không gọi nhà cung cấp bên ngoài — cùng luật với `summarize_messages`.

    Không phải để chạy nhanh: một bài test khẳng định "nội dung mơ hồ phải vào
    hàng chờ thủ công" mà kết quả phụ thuộc model hôm nay trả gì thì nó không
    khẳng định được điều gì cả.
    """
    return os.getenv("TESTING", "false").lower() != "true" and llm_available()


async def _classify(note: str) -> ComplaintTriage:
    if not _llm_enabled():
        return triage_complaint_offline(note)
    return await triage_complaint(note)


def _has_agent_message(db: Session, conversation: Conversation) -> bool:
    return any(message.role is MessageRole.AGENT for message in list_messages(db, conversation.conversation_id))


def _append_agent_message(db: Session, conversation: Conversation, body: str) -> None:
    """Ghi lượt của agent, bỏ qua khi nó lặp lại y hệt câu vừa nói.

    Refresh và retry là chuyện bình thường ở kênh chat. Không có phép so này thì
    một lần tải lại trang biến thành một câu hỏi trùng trong bằng chứng.
    """
    history = list_messages(db, conversation.conversation_id)
    for message in reversed(history):
        if message.role is MessageRole.AGENT:
            if message.body == body:
                return
            break
    append_message(db, conversation.conversation_id, role=MessageRole.AGENT, body=body)


def _apply_action(db: Session, conversation: Conversation, intake: IntakeSession, action: IntakeActionRequest) -> str:
    """Thi hành một thao tác bấm nút. Trả lại câu ghi vào transcript thay lời khách."""
    kind = (action.kind or "").strip()

    if kind == "select_transaction":
        tx_id = (action.tx_id or "").strip()
        shown = {str(item.get("tx_id")) for item in (intake.candidates or [])}
        if tx_id not in shown:
            raise IntakeCandidateError("Giao dịch được chọn không nằm trong danh sách mình vừa đưa ra")
        # Ảnh chụp chỉ chứng minh khách đã **nhìn thấy** mã này. Quyền sở hữu
        # vẫn phải hỏi lại DB: danh sách cũ không phải giấy phép truy cập.
        transaction = TransactionRepository(db).get_transaction_by_tx_id(tx_id)
        if transaction is None or transaction.owner_id != conversation.customer_id:
            raise IntakeCandidateError("Giao dịch được chọn không hợp lệ")
        intake.selected_tx_id = tx_id
        intake.confirmation_token = None
        return f"Tôi chọn giao dịch {tx_id}."

    if kind == "change_transaction":
        intake.selected_tx_id = None
        intake.confirmation_token = None
        intake.candidates = []
        return "Tôi muốn chọn lại giao dịch."

    if kind == "other_problem":
        intake.category = OTHER_CATEGORY
        intake.reason_code = OTHER_REASON
        intake.confirmation_token = None
        # Khách tự chọn thì agent không được phân loại đè lên ở lượt sau.
        _merge_slots(intake, {"category_locked": True})
        return "Vấn đề của tôi không thuộc các loại trên."

    if kind == "answer":
        name = (action.field or "").strip()
        raw = (action.value or "").strip()
        if name == "service_delivered":
            value: Any = raw.lower() in {"true", "1", "yes", "da", "đã", "roi", "rồi"}
        elif name == "merchant_type":
            allowed = {str(option.get("value")) for option in merchant_type_options()}
            if raw not in allowed:
                raise IntakeActionError("Nhóm dịch vụ không hợp lệ")
            value = raw
        else:
            raise IntakeActionError(f"Không nhận thao tác trả lời cho trường {name!r}")
        _merge_slots(intake, {name: value})
        intake.confirmation_token = None
        return f"Tôi trả lời {name}: {raw}."

    raise IntakeActionError(f"Thao tác {kind!r} không hợp lệ")


def _build_response(
    db: Session,
    conversation: Conversation,
    intake: IntakeSession,
    step: _Step,
) -> IntakeTurnResponse:
    from src.api.conversations import _to_view  # hình dạng transcript là hợp đồng của R1

    view = _to_view(db, conversation)
    slots = {key: value for key, value in dict(intake.slots or {}).items() if not key.startswith("category_")}
    return IntakeTurnResponse(
        conversation_id=conversation.conversation_id,
        intake_state=intake.state,
        phase=conversation.phase.value,
        can_send_message=conversation.phase is ConversationPhase.OPEN,
        question=step.question or None,
        candidates=step.candidates,
        next_actions=step.next_actions,
        confirmation=step.confirmation,
        ticket_id=intake.ticket_id or conversation.ticket_id,
        slots=slots,
        messages=view.messages,
    )


async def run_turn(
    db: Session,
    *,
    conversation_id: str,
    authenticated_user_id: str,
    text: str | None = None,
    action: IntakeActionRequest | None = None,
) -> IntakeTurnResponse:
    """Một lượt tiếp nhận. **Không bao giờ** tạo ticket — xem `confirm_submission`.

    Gọi lại với `text=None, action=None` là cách hợp lệ để lấy lại bước hiện tại
    sau khi tải lại trang, và nó không sinh thêm lượt nào trong transcript.
    """
    conversation = require_conversation(db, conversation_id)
    assert_owner(conversation, authenticated_user_id)
    _assert_open(conversation)

    intake = _get_or_create_intake(db, conversation)
    if intake.state == IntakeState.CREATED.value:
        raise IntakeAlreadySubmittedError(
            f"Đoạn hội thoại này đã gửi khiếu nại {intake.ticket_id}. Vui lòng mở đoạn chat mới cho vấn đề khác."
        )
    if intake.customer_id != conversation.customer_id:
        # Chỉ tới được đây nếu dữ liệu đã hỏng. Dừng trước khi nó thành ticket.
        raise ConversationOwnerError("Trạng thái tiếp nhận không khớp chủ đoạn hội thoại")

    cleaned = (text or "").strip()
    if cleaned:
        append_message(
            db,
            conversation_id,
            role=MessageRole.CUSTOMER,
            body=cleaned,
            authenticated_user_id=authenticated_user_id,
        )
        _record_statement(intake, cleaned)
        _apply_correction(intake, extract_slots(cleaned))

    if action is not None:
        echo = _apply_action(db, conversation, intake, action)
        append_message(
            db,
            conversation_id,
            role=MessageRole.CUSTOMER,
            body=echo,
            authenticated_user_id=authenticated_user_id,
        )

    announcement = ""
    if not dict(intake.slots or {}).get("category_locked") and (cleaned or intake.category is None):
        # Phân loại lại sau **mỗi** lượt khách kể thêm. Chốt nhãn ở lượt đầu rồi
        # thôi nghĩa là một câu mở đầu mơ hồ ("ví tôi có vấn đề") sẽ giam cả
        # phiên trong `other_problem` kể cả khi lượt sau khách nói rõ hẳn ra.
        # Ngoại lệ duy nhất là khi khách **tự bấm** "Vấn đề khác": lựa chọn của
        # người thì agent không được đoán đè lên.
        triage = await _classify(_note_from(intake))
        if triage.category != intake.category:
            intake.category = triage.category
            intake.reason_code = triage.reason_code
            # Nhãn đổi thì bản tóm tắt khách đã đọc không còn đúng nữa.
            intake.confirmation_token = None
            # ADR-007: nhãn NLU là **đề xuất**. Khách phải đọc câu mô tả hành vi
            # và vẫn còn lối ra "Vấn đề khác" ở mọi bước sau đó.
            announcement = triage.confirmation_message

    step = _advance(db, intake)
    if announcement:
        step.question = f"{announcement}\n\n{step.question}"

    intake.updated_at = datetime.now(UTC)
    # Lượt không mang gì mới là một lần tải lại trang, không phải một lượt hội
    # thoại. Nó dựng lại bước hiện tại nhưng không được ghi thêm vào bằng chứng.
    had_input = bool(cleaned) or action is not None
    if step.question and (had_input or not _has_agent_message(db, conversation)):
        _append_agent_message(db, conversation, step.question)
    db.commit()

    return _build_response(db, conversation, intake, step)


# ---------------------------------------------------------------- xác nhận cuối


@dataclass(frozen=True)
class IntakeSubmission:
    """Kết quả lượt xác nhận, kèm dữ liệu tầng API cần để kích hoạt engine."""

    response: IntakeTurnResponse
    ticket_id: str
    ticket_state: str
    #: `False` khi lượt này chỉ trả lại ticket đã tạo trước đó (refresh/retry).
    created: bool


def _lock_after_submit(db: Session, conversation: Conversation, *, ticket_state: str) -> None:
    """Chuyển thread sang `LOCKED` ngay khi ticket ra đời.

    Khóa ở đây chứ không đợi hook S-12: giữa lúc tiếp nhận và lúc engine chạm
    trạng thái đầu tiên vẫn còn một khoảng, và trong khoảng đó khách gõ thêm sẽ
    tạo ra lời khai không nằm trong hồ sơ đã gửi.

    `locked_reason` mang đúng `TicketState` lúc tiếp nhận để giao diện nói được
    *đang chờ ai*; hook S-12 sẽ ghi đè khi có trạng thái thật tiếp theo.
    """
    from src.services.conversation_summary_service import ensure_summary

    conversation.phase = ConversationPhase.LOCKED
    conversation.locked_reason = ticket_state
    db.flush()
    try:
        ensure_summary(db, conversation)
    except Exception as exc:
        # Tóm tắt chỉ là tiện ích đọc (ADR-009). Nó hỏng thì hồ sơ vẫn phải gửi.
        logger.warning("Không tạo được tóm tắt cho thread %s: %s", conversation.conversation_id, exc)


def _submitted_step() -> _Step:
    """Sau khi gửi, không còn thao tác nào hợp lệ: thread đã khóa, giao diện chỉ đọc."""
    return _Step(question="")


def confirm_submission(
    db: Session,
    *,
    conversation_id: str,
    authenticated_user_id: str,
    confirmation_token: str,
) -> IntakeSubmission:
    """Tạo đúng **một** ticket cho thread này, qua đúng đường tiếp nhận của form.

    Ba lớp chống trùng, xếp từ ngoài vào:

    1. `intake.ticket_id` đã có → trả lại nguyên ticket cũ, không gọi gì thêm.
    2. `confirmation_token` phải khớp bản hệ thống đang giữ — mọi lần bấm lại
       đều mang cùng token, nên chúng gộp về đúng một lần tạo.
    3. `UNIQUE(conversation.ticket_id)` ở tầng DB là chốt cuối cho hai request
       chạy song song.
    """
    conversation = require_conversation(db, conversation_id)
    assert_owner(conversation, authenticated_user_id)

    intake = get_intake_session(db, conversation_id)
    if intake is None:
        raise IntakeStepError("Chưa có nội dung tiếp nhận nào để xác nhận")

    if intake.ticket_id:
        state = _ticket_state_of(db, intake.ticket_id)
        return IntakeSubmission(
            response=_build_response(db, conversation, intake, _submitted_step()),
            ticket_id=intake.ticket_id,
            ticket_state=state,
            created=False,
        )

    _assert_open(conversation)
    if intake.state not in {IntakeState.CONFIRMING.value, IntakeState.SUBMITTING.value}:
        raise IntakeStepError("Chưa tới bước xác nhận. Bạn xem lại bản tóm tắt trước khi gửi nhé")
    if not intake.confirmation_token or confirmation_token != intake.confirmation_token:
        raise IntakeConfirmationMismatchError(
            "Bản xác nhận đã thay đổi. Bạn xem lại bản tóm tắt mới nhất rồi gửi lại nhé"
        )
    if not intake.selected_tx_id:
        raise IntakeStepError("Chưa chọn giao dịch cho khiếu nại này")

    intake.state = IntakeState.SUBMITTING.value
    intake.updated_at = datetime.now(UTC)
    db.flush()

    created = _create_ticket(db, conversation, intake)
    return created


def _ticket_state_of(db: Session, ticket_id: str) -> str:
    from src.models.ticket import Ticket

    ticket = db.get(Ticket, ticket_id)
    return ticket.state if ticket is not None else ""


def _create_ticket(db: Session, conversation: Conversation, intake: IntakeSession) -> IntakeSubmission:
    """Gọi đúng `POST /complaints` — không có đường tạo ticket thứ hai.

    Import muộn có chủ đích: đây là service gọi ngược lên tầng API, và việc gọi
    ngược đó là **cố ý**. Mọi cổng kiểm tra của form (reason hợp lệ, field bắt
    buộc, chủ sở hữu giao dịch, cửa sổ khiếu nại, chống trùng ticket, đóng băng
    `workflow_version_id`, audit) chỉ tồn tại ở một chỗ, và chat phải đi qua
    đúng chỗ đó chứ không được có bản sao dễ dãi hơn.
    """
    from fastapi import HTTPException

    from src.agents.state import ComplaintCategory
    from src.api.complaints import create_complaint
    from src.models.complaints import ComplaintCreateRequest
    from src.services.conversation_service import attach_ticket

    slots = dict(intake.slots or {})
    request = ComplaintCreateRequest(
        category=ComplaintCategory(str(intake.category)),
        reason_code=str(intake.reason_code),
        tx_id=str(intake.selected_tx_id),
        note=_note_from(intake),
        merchant_type=slots.get("merchant_type"),
        service_delivered=slots.get("service_delivered"),
    )

    try:
        result = create_complaint(request, conversation.customer_id, db)
    except HTTPException as exc:
        # Cổng kiểm tra của form từ chối. Đưa thread về đúng bước xác nhận và
        # nói lý do ngay trong chat: khách đóng tab rồi mở lại vẫn đọc được.
        intake.state = IntakeState.CONFIRMING.value
        detail: dict[str, Any] = exc.detail if isinstance(exc.detail, dict) else {}
        _append_agent_message(db, conversation, _rejection_message(str(detail.get("error_code", ""))))
        db.commit()
        raise

    attach_ticket(db, conversation.conversation_id, result.ticket_id)
    _append_agent_message(db, conversation, _receipt_message(result.ticket_id, str(intake.selected_tx_id)))
    _lock_after_submit(db, conversation, ticket_state=result.state.value)

    intake.ticket_id = result.ticket_id
    intake.state = IntakeState.CREATED.value
    intake.updated_at = datetime.now(UTC)
    db.commit()

    log_activity(
        ticket_id=result.ticket_id,
        actor=conversation.customer_id,
        action="INTAKE_CONFIRMED",
        input_data={
            "conversation_id": conversation.conversation_id,
            "tx_id": intake.selected_tx_id,
            "category": intake.category,
            "reason_code": intake.reason_code,
        },
        output_summary=f"Tạo ticket {result.ticket_id} từ kênh hội thoại sau xác nhận của khách",
    )

    return IntakeSubmission(
        response=_build_response(db, conversation, intake, _submitted_step()),
        ticket_id=result.ticket_id,
        ticket_state=result.state.value,
        created=True,
    )


#: Câu chữ cho từng lý do từ chối của `POST /complaints`. Không câu nào nói về
#: khả năng được hoàn tiền — ticket còn chưa tồn tại.
_REJECTION_MESSAGES: dict[str, str] = {
    "DUPLICATE_TICKET": (
        "Giao dịch này đã có một khiếu nại đang được xử lý. "
        "Bạn theo dõi hồ sơ đang mở nhé, mình không tạo thêm hồ sơ trùng."
    ),
    "OUT_OF_CLAIM_WINDOW": (
        "Giao dịch này đã quá thời hạn tiếp nhận khiếu nại. "
        "Bạn chọn giúp mình giao dịch khác hoặc liên hệ tổng đài để được hỗ trợ nhé."
    ),
    "NOT_OWNER": "Mình không tra được giao dịch này trong tài khoản của bạn. Bạn chọn lại giúp mình nhé.",
    "MISSING_REFUND_CONTEXT": "Mình còn thiếu thông tin bắt buộc cho loại khiếu nại này. Mình hỏi lại bạn nhé.",
    "INVALID_REASON_CODE": "Lý do khiếu nại chưa hợp lệ. Bạn chọn lại giúp mình nhé.",
}


def _rejection_message(error_code: str) -> str:
    return _REJECTION_MESSAGES.get(
        error_code,
        "Mình chưa gửi được hồ sơ này. Bạn thử lại hoặc chọn lại giao dịch giúp mình nhé.",
    )

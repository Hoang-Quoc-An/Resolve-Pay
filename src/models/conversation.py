"""Bảng `conversation` và `message` — xương sống kênh hội thoại của v3.

Đặc tả: `docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md` §5 và ADR-008.

Ba ràng buộc ở tầng dữ liệu, không phải quy ước:

1. **`ticket_id` nullable.** Thread sinh **trước** ticket (khách còn đang kể), và
   có thread không bao giờ sinh ticket (chỉ hỏi đáp rồi thôi). Đặt nó thành khóa
   chính là phải sửa lại toàn bộ khi cắm hook đẩy thông báo.
2. **`UNIQUE(ticket_id)` khi không NULL.** Mỗi ticket đúng một thread. Yêu cầu
   gốc là báo về *"đúng đoạn chat của mã khiếu nại đó"*; một thread ôm nhiều
   ticket thì câu đó mất nghĩa và transcript gửi nhân viên lẫn ca khác. Cả SQLite
   lẫn PostgreSQL đều coi các giá trị NULL là khác nhau, nên nhiều thread chưa
   gắn ticket vẫn cùng tồn tại được.
3. **`message` append-only.** Không `UPDATE`, không `DELETE` — cùng ràng buộc đã
   áp cho `activity_log` từ v1. Transcript là bằng chứng cho R3 (ADR-009); bằng
   chứng sửa được thì không phải bằng chứng.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class ConversationPhase(StrEnum):
    """Ba pha của đoạn chat — `27-kenh-hoi-thoai.md` §1.

    Cố ý **không trùng tên** với bất kỳ giá trị nào của `TicketState`. Pha cuối
    tên `ENDED` chứ không phải `CLOSED` vì `CLOSED` đã là một `TicketState`; dùng
    lại tên đó sẽ tạo hai thứ khác nhau cùng tên trong cùng một luồng.
    """

    OPEN = "OPEN"
    LOCKED = "LOCKED"
    ENDED = "ENDED"


class ConversationType(StrEnum):
    """Loại/mục đích của đoạn hội thoại — `complaint_intake` hoặc `policy_qa`."""

    COMPLAINT_INTAKE = "complaint_intake"
    POLICY_QA = "policy_qa"


class MessageRole(StrEnum):
    """Ai phát ngôn. `system` là message do hook S-12 đẩy vào, không do LLM soạn."""

    CUSTOMER = "customer"
    AGENT = "agent"
    SYSTEM = "system"


class MessageImmutableError(RuntimeError):
    """Có đường sửa hoặc xóa một message đã ghi — vi phạm ràng buộc append-only."""


class Conversation(Base):
    __tablename__ = "conversation"
    __table_args__ = (
        # Mỗi ticket đúng một thread. NULL không tính vào ràng buộc này.
        UniqueConstraint("ticket_id", name="uq_conversation_ticket_id"),
        Index("ix_conversation_customer_id", "customer_id"),
        Index("ix_conversation_phase", "phase"),
        Index("ix_conversation_customer_type", "customer_id", "conversation_type"),
    )

    conversation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customer.customer_id"), nullable=False)
    conversation_type: Mapped[ConversationType] = mapped_column(
        SQLAlchemyEnum(
            ConversationType,
            name="conversation_type",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
        default=ConversationType.COMPLAINT_INTAKE,
    )
    #: Gắn khi ticket được tạo, không phải lúc mở thread. Xem ghi chú đầu tệp.
    #:
    #: Cố ý **không** đặt khóa ngoại sang `ticket`: thread demo và thread trong
    #: fixture trỏ tới mã ticket chưa có bản ghi SQL, và khóa ngoại ở đây chỉ đổi
    #: một lỗi tra cứu rõ ràng thành một lỗi ràng buộc lúc ghi.
    ticket_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: Thread khiếu nại lại trỏ về ticket bị từ chối. `ENDED` là vĩnh viễn (I15)
    #: nên khiếu nại lại luôn là thread **mới**, không phải mở lại thread cũ.
    parent_ticket_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    phase: Mapped[ConversationPhase] = mapped_column(
        SQLAlchemyEnum(
            ConversationPhase,
            name="conversation_phase",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
        default=ConversationPhase.OPEN,
    )
    #: `TicketState` đang giữ thread ở pha `LOCKED` — khách đang chờ ai. Giao diện
    #: đọc trường này để hiện *chờ ai* và *tối đa bao lâu*; ô nhập mờ đi mà không
    #: nói lý do thì khách hiểu là bị bỏ rơi.
    locked_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Message(Base):
    """Một lượt trong đoạn chat. Chỉ có đường ghi thêm — xem ghi chú đầu tệp."""

    __tablename__ = "message"
    __table_args__ = (
        # Idempotency của seam S-12: một `(ticket, target_state)` sinh **đúng một**
        # message hệ thống, nên engine chạy lại không đẻ message trùng. Message của
        # khách và của agent mang `ticket_state = NULL` và NULL không đụng ràng
        # buộc này, nên khách vẫn gõ được bao nhiêu lượt tùy ý.
        UniqueConstraint("conversation_id", "ticket_state", name="uq_message_conversation_ticket_state"),
        # Thứ tự transcript là thứ tự bằng chứng: nó phải bám vào một số tăng dần,
        # không bám vào dấu thời gian — hai message sinh trong cùng một mili giây
        # là chuyện bình thường khi hook đẩy thông báo ngay sau lượt của khách.
        UniqueConstraint("conversation_id", "seq", name="uq_message_conversation_seq"),
        Index("ix_message_conversation_id", "conversation_id"),
    )

    message_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversation.conversation_id"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[MessageRole] = mapped_column(
        SQLAlchemyEnum(
            MessageRole,
            name="message_role",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    #: Chỉ message hệ thống mới mang trạng thái ticket, để truy ngược được message
    #: này báo cho trạng thái nào. Message của khách và của agent luôn để NULL.
    ticket_state: Mapped[str | None] = mapped_column(String(50), nullable=True)


class ConversationSummary(Base):
    """Bản tóm tắt AI được đóng băng cùng transcript (ADR-009).

    Nó là tiện ích đọc duy nhất cho một thread, tuyệt đối không phải dữ liệu đầu
    vào của engine hay của quyết định phê duyệt. ``UNIQUE(conversation_id)`` là
    phần bảo đảm hai người duyệt luôn đọc đúng cùng một bản tóm tắt.
    """

    __tablename__ = "conversation_summary"
    __table_args__ = (
        UniqueConstraint("conversation_id", name="uq_conversation_summary_conversation_id"),
        Index("ix_conversation_summary_conversation_id", "conversation_id"),
    )

    summary_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversation.conversation_id"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


@event.listens_for(Message, "before_update", propagate=True)
def _block_message_update(mapper: Any, connection: Any, target: Message) -> None:
    """Chặn mọi đường sửa message ở tầng ORM.

    Ràng buộc append-only của `activity_log` ở v1 chỉ là quy ước trong tài liệu:
    không có gì ngăn một lần refactor sau này thêm đường sửa. Ở đây nó là một
    ngoại lệ ném ra lúc chạy, nên test khẳng định được — và một `UPDATE` viết
    nhầm hỏng ngay tại chỗ thay vì hỏng âm thầm.
    """
    raise MessageImmutableError(
        f"Message {target.message_id} là bằng chứng append-only, không sửa được (27-kenh-hoi-thoai §5)"
    )


@event.listens_for(Message, "before_delete", propagate=True)
def _block_message_delete(mapper: Any, connection: Any, target: Message) -> None:
    """Chặn mọi đường xóa message ở tầng ORM. Xem `_block_message_update`."""
    raise MessageImmutableError(
        f"Message {target.message_id} là bằng chứng append-only, không xóa được (27-kenh-hoi-thoai §5)"
    )


# ---------------------------------------------------------------- hợp đồng đọc


class MessageView(BaseModel):
    """Một lượt trong transcript. Hình dạng này là seam S-12 và S-13."""

    message_id: str
    role: MessageRole
    body: str
    created_at: str
    #: Chỉ khác `None` ở message hệ thống — truy ngược được message báo cho trạng thái nào.
    ticket_state: str | None = None


class ConversationView(BaseModel):
    """Đoạn hội thoại kèm transcript đầy đủ — không cắt bớt (I16)."""

    conversation_id: str
    customer_id: str
    conversation_type: ConversationType = ConversationType.COMPLAINT_INTAKE
    ticket_id: str | None = None
    parent_ticket_id: str | None = None
    phase: ConversationPhase
    #: `TicketState` khách đang chờ. Giao diện đọc để hiện *chờ ai* và *bao lâu*.
    locked_reason: str | None = None
    #: Suy ra từ `phase`, không phải một cờ lưu riêng. Giao diện không được tự
    #: tính lại điều kiện này — chặn thật nằm ở tầng service, đây chỉ là gợi ý
    #: để ô nhập hiển thị đúng.
    can_send_message: bool
    created_at: str
    ended_at: str | None = None
    messages: list[MessageView] = Field(default_factory=list)


class ConversationSummaryView(BaseModel):
    """Hợp đồng R3: UI tự gắn nhãn AI, nên body không được chứa nhãn đó."""

    conversation_id: str
    body: str
    message_count: int
    created_at: str

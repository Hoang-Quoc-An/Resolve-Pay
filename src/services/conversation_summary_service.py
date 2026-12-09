"""Tóm tắt đóng băng cho hồ sơ nhân viên (R3, ADR-009)."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.models.conversation import Conversation, ConversationPhase, ConversationSummary, Message

logger = logging.getLogger(__name__)


class ConversationSummaryNotReadyError(RuntimeError):
    """Transcript còn mở nên chưa phải bằng chứng bất biến để tóm tắt."""


def get_summary(session: Session, conversation_id: str) -> ConversationSummary | None:
    return session.scalar(select(ConversationSummary).where(ConversationSummary.conversation_id == conversation_id))


def ensure_summary(
    session: Session,
    conversation: Conversation,
    *,
    summarizer: Callable[[list[Message]], str] | None = None,
) -> ConversationSummary:
    """Trả lại bản đã có hoặc sinh đúng một lần sau khi thread bị khóa.

    Hàm nhận Session của caller để việc đổi pha và lưu summary là một transaction.
    Một lỗi nhà cung cấp LLM không được làm ticket thoát khỏi pha ``LOCKED``;
    fallback trích rút vẫn ghi một tiện ích đọc trung thực với transcript.
    """
    existing = get_summary(session, conversation.conversation_id)
    if existing is not None:
        return existing
    if conversation.phase not in {ConversationPhase.LOCKED, ConversationPhase.ENDED}:
        raise ConversationSummaryNotReadyError("Chỉ được tóm tắt transcript đã khóa")

    messages = list(
        session.scalars(
            select(Message).where(Message.conversation_id == conversation.conversation_id).order_by(Message.seq)
        ).all()
    )
    create = summarizer or summarize_messages
    body = create(messages).strip()
    if not body:
        body = _extractive_fallback(messages)
    summary = ConversationSummary(
        summary_id=f"CSM-{uuid4().hex[:16]}",
        conversation_id=conversation.conversation_id,
        body=body,
        message_count=len(messages),
        created_at=datetime.now(UTC),
    )
    try:
        # UNIQUE(conversation_id) vẫn là chốt cuối khi hai nhân viên mở cùng một
        # hồ sơ đúng lúc. Savepoint giữ transaction hội thoại của caller còn dùng
        # được nếu request còn lại đã kịp tạo summary trước.
        with session.begin_nested():
            session.add(summary)
            session.flush()
        return summary
    except IntegrityError:
        existing = get_summary(session, conversation.conversation_id)
        if existing is not None:
            return existing
        raise


def summarize_messages(messages: list[Message]) -> str:
    """Dùng LLM khi có thể; không cho lỗi hạ tầng đổi bản chất hồ sơ.

    Prompt yêu cầu ưu tiên lần đính chính gần nhất. UI hiển thị nhãn ``AI tóm
    tắt`` cố định nên câu trả lời không được tự thêm nhãn hay tự nhận là bằng
    chứng.
    """
    # Bộ test không được gọi nhà cung cấp bên ngoài; fallback là trích nguyên văn
    # nên vẫn phù hợp để kiểm các ràng buộc lưu một lần và đọc cạnh transcript.
    if os.getenv("TESTING", "false").lower() == "true":
        return _extractive_fallback(messages)

    transcript = "\n".join(f"[{item.message_id}] {item.role.value}: {item.body}" for item in messages)
    prompt = (
        "Tóm tắt hội thoại cho nhân viên xử lý khiếu nại bằng tiếng Việt, tối đa 6 gạch đầu dòng. "
        "Chỉ dùng dữ kiện có trong transcript. Khi khách sửa, phủ định hoặc rút lại thông tin, "
        "chỉ nêu thông tin cuối cùng và nói rõ đó là đính chính nếu cần. Không suy đoán kết quả, "
        "không khuyến nghị phê duyệt, không thêm nhãn AI hay lời chào.\n\nTRANSCRIPT:\n" + transcript
    )
    try:
        from src.services.llm import get_llm

        result = get_llm().invoke(prompt)
        content = str(getattr(result, "content", "")).strip()
        if content:
            return content
    except Exception as exc:  # fallback giữ ticket và bằng chứng luôn đọc được
        logger.warning("Không gọi được LLM để tóm tắt hội thoại, dùng bản trích rút: %s", exc)
    return _extractive_fallback(messages)


def _extractive_fallback(messages: list[Message]) -> str:
    """Đường lùi an toàn: không diễn giải, giữ nguyên từng lời khách nói."""
    customer_lines = [f"- [{item.message_id}] {item.body}" for item in messages if item.role.value == "customer"]
    if not customer_lines:
        return "- Chưa có nội dung do khách hàng cung cấp trong hội thoại."
    return "Các lời trình bày của khách (đọc transcript để đối chiếu):\n" + "\n".join(customer_lines)

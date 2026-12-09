"""Nghiệm thu R3: summary là tiện ích đọc đóng băng, không phải bằng chứng."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.conversation import Conversation, ConversationPhase, ConversationSummary, Message, MessageRole
from src.services.conversation_summary_service import ensure_summary
from src.services.db import init_db, seed_database


def test_summary_chi_sinh_mot_lan_khi_thread_da_khoa(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'summary.db'}")
    init_db(engine)
    seed_database(engine)
    with Session(engine) as session, session.begin():
        conversation = Conversation(
            conversation_id="CNV-SUMMARY-1",
            customer_id="cus_882",
            phase=ConversationPhase.LOCKED,
            created_at=datetime.now(UTC),
        )
        session.add(conversation)
        session.add_all(
            [
                Message(
                    message_id="MSG-SUMMARY-1",
                    conversation_id=conversation.conversation_id,
                    seq=1,
                    role=MessageRole.CUSTOMER,
                    body="Số tiền là 450 nghìn. À không, 550 nghìn.",
                    created_at=datetime.now(UTC),
                ),
                Message(
                    message_id="MSG-SUMMARY-2",
                    conversation_id=conversation.conversation_id,
                    seq=2,
                    role=MessageRole.CUSTOMER,
                    body="Lúc đầu tưởng chưa có mạng, nhưng kiểm tra lại thì có mạng rồi.",
                    created_at=datetime.now(UTC),
                ),
            ]
        )
        first = ensure_summary(session, conversation)
        second = ensure_summary(session, conversation, summarizer=lambda _: "Bản khác không được phép xuất hiện")
        assert first.summary_id == second.summary_id
        assert second.body == first.body
        assert "550 nghìn" in first.body
        assert "có mạng rồi" in first.body
        assert session.query(ConversationSummary).filter_by(conversation_id=conversation.conversation_id).count() == 1

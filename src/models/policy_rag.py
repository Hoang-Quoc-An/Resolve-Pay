"""SQLAlchemy ORM models cho Policy Document và RAG Policy Chunks (Doc 28 §5)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, String, Text

from src.services.db import Base


class PolicyDocument(Base):
    """Bảng quản lý tài liệu chính sách (Doc 28 §5)."""

    __tablename__ = "policy_document"

    doc_id = Column(String, primary_key=True)
    source_type = Column(String, nullable=False)
    path = Column(String, nullable=False)
    title = Column(String, nullable=False)
    indexed_at = Column(DateTime, default=lambda: datetime.now(UTC))
    content_hash = Column(String, nullable=True)


class PolicyChunk(Base):
    """Bảng quản lý Chunks cắt đoạn chính sách phục vụ Vector/Hybrid Search (Doc 28 §5)."""

    __tablename__ = "policy_chunk"

    chunk_id = Column(String, primary_key=True)
    doc_id = Column(String, nullable=False)
    clause_code = Column(String, nullable=True, index=True)
    heading = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    indexed_at = Column(DateTime, default=lambda: datetime.now(UTC))

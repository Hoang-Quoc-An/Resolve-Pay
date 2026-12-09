"""NLU Classifier API Endpoint — Role 1 (Huy).

Đặc tả: `docs/03-ky-thuat/03-ai-rag-va-quan-sat.md` §1.1 · ADR-007.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from src.services.nlu_service import (
    classify_complaint_text,
    get_behavioral_description,
)

router = APIRouter(prefix="/nlu", tags=["NLU Classification"])


class NLUClassifyRequest(BaseModel):
    """Payload đầu vào cho NLU phân loại mô tả sự cố."""

    note: str = Field(..., max_length=500, description="Mô tả sự cố của khách hàng (<= 500 ký tự)")
    transaction_context: dict[str, Any] | None = Field(default=None, description="Ngữ cảnh giao dịch liên quan nếu có")


class NLUClassifyResponse(BaseModel):
    """Hợp đồng đầu ra của NLU theo 28-nlu-va-rag.md §1.1."""

    category: str = Field(..., description="Thuộc FACT_DOMAINS['category'] (4 giá trị đóng)")
    reason_code: str = Field(..., description="Thuộc allowed_reason_codes(category)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Độ tin cậy [0.0, 1.0]")
    evidence_span: list[int] = Field(..., min_length=2, max_length=2, description="Vị trí [start, end] trong văn bản")
    behavioral_description: str = Field(..., description="Câu mô tả hành vi để Agent chốt lại với khách hàng (ADR-007)")


@router.post("/classify", response_model=NLUClassifyResponse, status_code=status.HTTP_200_OK)
async def classify_nlu_endpoint(request: NLUClassifyRequest) -> NLUClassifyResponse:
    """POST /nlu/classify: Phân loại mô tả sự cố sang category và reason_code đề xuất."""
    result = classify_complaint_text(request.note, request.transaction_context)
    desc = get_behavioral_description(result.category, result.reason_code)

    return NLUClassifyResponse(
        category=result.category,
        reason_code=result.reason_code,
        confidence=result.confidence,
        evidence_span=result.evidence_span,
        behavioral_description=desc,
    )

"""API tối thiểu cho trợ lý khách hàng; mọi output AI đều chỉ là đề xuất."""

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.api.transactions import get_authenticated_user_id
from src.services.assistant_service import triage_complaint
from src.services.rag_service import query_policy_chat

router = APIRouter(prefix="/assistant", tags=["Customer assistant"])


class ComplaintTriageRequest(BaseModel):
    note: str = Field(..., min_length=1, max_length=500)


class PolicyQuestionRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    # Giữ tối đa hai câu trước để các câu hỏi nối tiếp không mất ngữ cảnh.
    context: list[str] = Field(default_factory=list, max_length=2)


@router.post("/complaint-triage")
async def complaint_triage(
    payload: ComplaintTriageRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    # Xác thực trước khi đưa bất kỳ dữ liệu khách nào tới provider ngoài.
    try:
        get_authenticated_user_id(authorization)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "SESSION_EXPIRED", "message": "Cần xác thực để dùng trợ lý"},
        ) from exc
    result = await triage_complaint(payload.note)
    return {
        "category": result.category,
        "reason_code": result.reason_code,
        "confidence": result.confidence,
        "evidence": result.evidence,
        "mode": result.mode,
        "confirmation_message": result.confirmation_message,
    }


@router.post("/policy-question")
async def policy_question(
    payload: PolicyQuestionRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    try:
        get_authenticated_user_id(authorization)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "SESSION_EXPIRED", "message": "Cần xác thực để dùng trợ lý"},
        ) from exc
    context = [item.strip()[:500] for item in payload.context if item.strip()][-2:]
    return query_policy_chat(
        payload.query,
        audience="customer",
        allow_ticket_lookup=False,
        conversation_context=context,
    )

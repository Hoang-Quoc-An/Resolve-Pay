"""API Router tra cứu chính sách (Policy Endpoints) - Role 4."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, status

from src.models.approval import Approver
from src.models.policy import PolicyCitationConfigurationError, PolicyNotEffectiveError, PolicyOverlapError
from src.services.policy_service import get_policy_citation as read_policy_citation
from src.services.policy_service import resolve_policy

router = APIRouter(prefix="/policies", tags=["Policies"])


def _require_staff_policy_access(authorization: str | None) -> Approver:
    from src.api.complaint_lists import _require_staff

    return _require_staff(authorization)


@router.get("/{clause_code}/citation", status_code=status.HTTP_200_OK)
async def get_policy_citation(
    clause_code: str,
    at: str | None = Query(default=None),
) -> dict:
    """Trả trích dẫn theo mã điều khoản cho UI, có kiểm tra hiệu lực nếu có mốc giao dịch."""
    try:
        citation = read_policy_citation(clause_code, at)
        if citation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": "POLICY_NOT_FOUND", "message": f"Không tìm thấy điều khoản {clause_code}"},
            )
        return citation
    except PolicyNotEffectiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error_code": "POLICY_NOT_EFFECTIVE", "message": str(exc)},
        ) from exc
    except PolicyOverlapError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error_code": "POLICY_OVERLAP", "message": str(exc)},
        ) from exc
    except PolicyCitationConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error_code": "POLICY_CITATION_CONFIG_ERROR", "message": str(exc)},
        ) from exc


@router.post("/search", status_code=status.HTTP_200_OK)
async def search_policy(payload: dict, authorization: Annotated[str | None, Header()] = None) -> dict:
    """Tra cứu lai (BM25/vector khi index sẵn có) cho cổng chính sách nội bộ."""
    from src.services.rag_service import query_policy_chat

    _require_staff_policy_access(authorization)

    query = str(payload.get("query") or payload.get("message") or "").strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error_code": "QUERY_REQUIRED", "message": "Câu hỏi tra cứu không được để trống"},
        )
    return query_policy_chat(query, audience="staff", allow_ticket_lookup=False)


@router.get("/{clause_code}", status_code=status.HTTP_200_OK)
async def get_policy_by_code(
    clause_code: str,
    at: str | None = Query(
        default=None,
        description="Mốc thời điểm giao dịch cần tra cứu (ISO8601, VD: 2026-08-05T09:00:00Z). Mặc định lấy thời điểm hiện tại.",
    ),
) -> dict:
    """GET /policies/{clause_code}: Tra cứu thông tin điều khoản và trích dẫn theo mốc thời gian giao dịch."""
    search_time = at or datetime.utcnow().isoformat()

    try:
        policy = resolve_policy(clause_code=clause_code, transaction_created_at=search_time)
        return {
            "policy_id": policy.policy_id,
            "clause_code": policy.clause_code,
            "source_type": policy.source_type,
            "source_ref": policy.source_ref,
            "effective_from": policy.effective_from,
            "effective_to": policy.effective_to,
            "outcome": policy.outcome,
            "citation_customer": policy.citation_customer,
            "citation_internal": policy.citation_internal,
        }

    except PolicyNotEffectiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "POLICY_NOT_EFFECTIVE",
                "message": str(exc),
            },
        )
    except PolicyOverlapError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "POLICY_OVERLAP",
                "message": str(exc),
            },
        )


@router.post("/nlu/classify", status_code=status.HTTP_200_OK)
async def classify_nlu_note(payload: dict) -> dict:
    """POST /policies/nlu/classify: Phân loại NLU câu văn tự do của khách hàng (ADR-007)."""
    from src.services.nlu_service import classify_customer_note

    note = str(payload.get("note", ""))
    result = classify_customer_note(note)
    return result.model_dump()


@router.post("/chat", status_code=status.HTTP_200_OK)
async def policy_chat_endpoint(payload: dict, authorization: Annotated[str | None, Header()] = None) -> dict:
    """POST /policies/chat: Chatbot hỏi đáp chính sách (RAG Pha 2, Doc 28)."""
    from src.services.rag_service import query_policy_chat

    _require_staff_policy_access(authorization)

    query = str(payload.get("message") or payload.get("query") or "")
    return query_policy_chat(query, audience="staff", allow_ticket_lookup=False)

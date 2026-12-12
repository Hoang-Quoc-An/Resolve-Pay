"""Role 2 ticket dispatch and feature-gated investigation demo endpoints."""

import logging
import os
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from src.agents.graph import agent
from src.agents.interpreter import WorkflowDefinitionError, available_workflow_versions, get_workflow
from src.agents.state import ProposalStatus, TicketState
from src.api.transactions import get_authenticated_user_id
from src.config import get_settings
from src.models.schemas import (
    DebugInvestigateRequest,
    DebugInvestigateResponse,
    DebugInvestigationDetails,
    DebugToolCall,
    RefundProposal,
    TicketCreateRequest,
    TicketDispatchResponse,
    WorkflowVersionSummary,
)
from src.services.approval_service import get_proposal_by_ticket, register_proposal
from src.services.db import SessionLocal, get_db
from src.services.logging_service import get_activity_logs, log_activity
from src.services.policy_service import resolve_policy
from src.services.state_machine import ticket_repo, transition_state
from src.services.ticket_query import customer_state_label
from src.services.transaction_repository import TransactionRepository

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Investigation"])


def _ticket_customer_identity(
    authorization: Annotated[str | None, Header()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> str:
    """Use signed sessions in runtime; retain the legacy header only in tests."""
    if os.getenv("TESTING", "false").lower() == "true" and x_user_id:
        return x_user_id
    return get_authenticated_user_id(authorization)


def _policy_timestamp(ticket: dict[str, Any]) -> str | datetime:
    """Resolve policy against the transaction time required by seam S-5."""
    tx_id = ticket.get("tx_id")
    if tx_id:
        with SessionLocal() as db:
            transaction = TransactionRepository(db).get_transaction_by_tx_id(str(tx_id))
            if transaction is not None:
                return transaction.created_at
    return str(ticket.get("transaction_created_at") or ticket.get("created_at") or datetime.now(UTC).isoformat())


def _http_error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )


# Trạng thái ticket đạt được sau khi rời khỏi chặng điều tra. `response_message`
# do engine điều tra sinh ra một lần và không được viết lại, nên với các trạng
# thái này nó đã cũ và mâu thuẫn với `state_label` — ví dụ khách đã được hoàn
# tiền nhưng vẫn đọc thấy "đang chờ duyệt".
_POST_INVESTIGATION_STATES = frozenset(
    {
        TicketState.APPROVED.value,
        TicketState.EXECUTING.value,
        TicketState.EXECUTED.value,
        TicketState.EXECUTION_FAILED.value,
        TicketState.REJECTED.value,
        TicketState.CLOSED.value,
        TicketState.ESCALATED_TIER.value,
        TicketState.ESCALATED_SLA.value,
    }
)


# Guardrail G1 — khách không được đọc câu khẳng định tiền đã hoàn về ví trước khi
# lệnh chuyển tiền thực sự chạy xong.
#
# Chỉ chặn đúng lời khẳng định đó. Trích dẫn chính sách hợp lệ vẫn nói "giao dịch
# đã chuyển thành công" về chính giao dịch gốc; cấm cụm "thành công" nói chung sẽ
# chặn nhầm và làm khách không xem được yêu cầu của mình.
_REFUND_CLAIM_PHRASES = (
    "đã hoàn tiền",
    "đã được hoàn tiền",
    "hoàn tiền thành công",
    "hoàn tất hoàn tiền",
    "đã chuyển tiền hoàn",
    "tiền đã về ví",
)

_SAFE_FALLBACK_LABEL = "Yêu cầu của quý khách đang được xử lý."

# Bước nào cổng khách hàng được thấy trên trang theo dõi.
#
# `activity_log` là sổ nội bộ, không phải nội dung gửi khách: `output_summary`
# mang mã phiên bản quy trình, mã rule và mã đề xuất
# (`workflow_version_id=WF-000001;rule_id=C1`, `proposal_id=RP-3DC074`), còn
# `decision_trace`, `classification`, `sla_breach` là ghi chép chỉ phục vụ điều
# tra và giải trình nội bộ. Khách chỉ được biết *bước nào đã chạy và lúc nào*;
# câu chữ mô tả do giao diện giữ, không lấy từ `output_summary`.
#
# Đây là allowlist có chủ đích chứ không phải blocklist: một tool mới thêm vào
# engine sẽ mặc định bị ẩn khỏi cổng khách cho tới khi có người cân nhắc và
# thêm tên vào đây. `CREATE_TICKET` cố ý nằm ngoài — giao diện đã dựng sẵn bước
# tiếp nhận, để lọt vào sẽ thành hai dòng trùng nhau.
_CUSTOMER_VISIBLE_ACTIONS = frozenset(
    {
        "tool.get_transaction_status",
        "tool.get_transaction_history",
        "return.sent",
        "return.reminder",
        "return.accepted",
        "return.completed",
        "return.rejected",
        "return.timeout",
        "return.review",
        "return.partner",
        "tool.check_duplicate_transaction",
        "tool.check_partner_bank_status",
        "tool.check_fraud_signal",
        "tool.propose_resolution",
        "tool.request_human_approval",
        "tool.escalate_to_human",
    }
)


def _enforce_refund_guardrail(state_label: str, state: str, ticket_id: str) -> str:
    """Thay câu chữ vi phạm bằng câu trung tính thay vì để lộ ra ngoài.

    Trả về câu an toàn thay vì ném lỗi: khách vẫn xem được yêu cầu, và lời khẳng
    định sai vẫn không bao giờ được gửi đi. Dùng kiểm tra thật chứ không dùng
    `assert`, vì `assert` bị loại bỏ khi chạy Python với cờ tối ưu hóa.
    """
    if state == TicketState.EXECUTED.value:
        return state_label

    lowered = state_label.lower()
    violation = next((phrase for phrase in _REFUND_CLAIM_PHRASES if phrase in lowered), None)
    if violation is None:
        return state_label

    logger.error(
        "Guardrail G1: câu chữ khẳng định hoàn tiền xuất hiện ở state %s (ticket %s, cụm %r)",
        state,
        ticket_id,
        violation,
    )
    return _SAFE_FALLBACK_LABEL


def _current_response_message(ticket: dict[str, Any], state: str) -> str | None:
    """Chỉ trả thông điệp điều tra khi nó còn đúng với trạng thái hiện tại."""
    if state in _POST_INVESTIGATION_STATES:
        return None
    return ticket.get("response_message")


async def _run_and_persist_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    ticket_id = str(ticket["ticket_id"])
    try:
        result = await agent.ainvoke(ticket)
        if isinstance(result.get("proposal"), dict):
            proposal = RefundProposal(**result["proposal"])
            register_proposal(proposal)
            result["proposal"] = proposal.model_dump(mode="json")
        ticket.update(result)
    except Exception as exc:
        previous_state = ticket.get("state", TicketState.NEW.value)
        # Không có dòng log này, engine hỏng hoàn toàn im lặng: lỗi chỉ nằm trong
        # trường `error` của ticket, mà trường đó không được đồng bộ xuống SQL.
        logger.exception("Engine điều tra thất bại cho ticket %s (state %s)", ticket_id, previous_state)
        ticket["state"] = TicketState.CLOSED.value
        ticket["error"] = f"AGENT_ERROR: {exc}"
        ticket.setdefault("activity_logs", []).append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "actor": "AI_AGENT",
                "from_state": previous_state,
                "to_state": TicketState.CLOSED.value,
                "reason": f"Lỗi xảy ra trong quá trình xử lý agent: {exc}",
            }
        )
    if ticket.get("state") == TicketState.AWAITING_RECIPIENT.value:
        from src.services.return_service import open_return

        return open_return(ticket)
    ticket_repo.save_ticket(ticket_id, ticket)
    return ticket


@router.post("/tickets", response_model=TicketDispatchResponse, status_code=200)
async def dispatch_ticket(
    payload: TicketCreateRequest,
    background_tasks: BackgroundTasks,
) -> TicketDispatchResponse:
    """Read an existing ticket and asynchronously trigger its investigation."""
    ticket = ticket_repo.get_ticket(payload.ticket_id)
    if ticket is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "TICKET_NOT_FOUND",
            f"Không tìm thấy ticket {payload.ticket_id}",
        )
    if ticket.get("state") not in (TicketState.NEW.value, None):
        raise _http_error(
            status.HTTP_409_CONFLICT,
            "ALREADY_PROCESSING",
            "Ticket đã bắt đầu xử lý hoặc không ở trạng thái NEW",
        )

    transition = transition_state(
        ticket,
        TicketState.VERIFYING_IDENTITY,
        reason="Tiếp nhận ticket và kích hoạt engine xử lý",
    )
    ticket.update(transition)
    ticket_repo.save_ticket(payload.ticket_id, ticket)

    if ticket.get("reason_code") == "khac":
        result = await _run_and_persist_ticket(ticket)
        return TicketDispatchResponse(
            ticket_id=payload.ticket_id,
            state=TicketState(result["state"]),
        )

    background_tasks.add_task(_run_and_persist_ticket, ticket)
    return TicketDispatchResponse(
        ticket_id=payload.ticket_id,
        state=TicketState.INVESTIGATING,
    )


def _tool_timeline(result: dict[str, Any]) -> list[DebugToolCall]:
    return [
        DebugToolCall(
            timestamp=str(event.get("timestamp", "")),
            tool_name=str(event.get("tool_name", "")),
            output_summary=str(event.get("output_summary", "")),
        )
        for event in result.get("activity_logs", [])
        if event.get("action") == "tool_call" and event.get("tool_name")
    ]


@router.get(
    "/internal/debug/workflow-versions",
    response_model=list[WorkflowVersionSummary],
)
async def debug_workflow_versions() -> list[WorkflowVersionSummary]:
    """Danh sách bản workflow chọn được ở màn S10."""
    if not get_settings().enable_debug_investigate:
        raise _http_error(status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Không tìm thấy tài nguyên")

    return [
        WorkflowVersionSummary(
            version_id=version.version_id,
            semver=version.semver,
            status=version.status,
            rule_count=sum(len(rules) for rules in version.rules_by_category.values()),
        )
        for version in available_workflow_versions()
    ]


@router.post(
    "/internal/debug/investigate",
    response_model=DebugInvestigateResponse,
)
async def debug_investigate(
    payload: DebugInvestigateRequest,
    db: Annotated[Session, Depends(get_db)],
) -> DebugInvestigateResponse:
    """Run the deterministic engine directly for the internal S10 demo."""
    if not get_settings().enable_debug_investigate:
        raise _http_error(status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Không tìm thấy tài nguyên")

    try:
        workflow = get_workflow(payload.workflow_version_id)
    except WorkflowDefinitionError as exc:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "WORKFLOW_VERSION_NOT_FOUND",
            f"Không tìm thấy workflow version {payload.workflow_version_id}",
        ) from exc

    repository = TransactionRepository(db)
    account = repository.get_account_by_customer_id(payload.authenticated_user_id)
    form_data: dict[str, Any] = {
        "otp_verified": True,
        "account_id": account.account_id if account is not None else None,
    }
    result = await agent.ainvoke(
        {
            "ticket_id": f"TCK-DEBUG-{uuid4().hex[:10].upper()}",
            "customer_id": payload.authenticated_user_id,
            "authenticated_user_id": payload.authenticated_user_id,
            "account_id": form_data["account_id"],
            "tx_id": payload.tx_id,
            "category": payload.category.value,
            "form_data": form_data,
            "state": TicketState.NEW.value,
            "workflow_version_id": workflow.version_id,
            "activity_logs": [],
        }
    )

    error_code = str(result.get("error", "")).partition(":")[0]
    if error_code == "NOT_OWNER":
        raise _http_error(
            status.HTTP_403_FORBIDDEN,
            "NOT_OWNER",
            "Bạn không có quyền truy cập giao dịch này",
        )

    duplicate = result.get("duplicate_info")
    details = None
    if isinstance(duplicate, dict):
        details = DebugInvestigationDetails(
            matched_tx_id=duplicate.get("matched_tx_id"),
            duplicate_amount=duplicate.get("duplicate_amount"),
            time_gap_seconds=duplicate.get("time_gap_seconds"),
            source=duplicate.get("source"),
        )

    trace = result.get("decision_trace") or {}
    return DebugInvestigateResponse(
        classification=result.get("classification"),
        evidence=result.get("evidence", []),
        clause_code=result.get("clause_code"),
        state=TicketState(result.get("state", TicketState.CLOSED.value)),
        tool_calls=_tool_timeline(result),
        details=details,
        workflow_version_id=workflow.version_id,
        workflow_semver=workflow.semver,
        rule_id=trace.get("rule_id"),
    )


# Bảng map câu chữ state_label chuẩn tiếng Việt hiển thị cho khách hàng (User Flow §4)


@router.get("/tickets/{ticket_id}")
async def get_ticket_detail(
    ticket_id: str,
    authenticated_user_id: Annotated[str, Depends(_ticket_customer_identity)],
) -> dict:
    """GET /tickets/{ticket_id}: Màn S4 - Xem tiến độ ticket cho khách (Kiểm tra PDPA & Guardrail G1)."""
    ticket = ticket_repo.get_ticket(ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "TICKET_NOT_FOUND", "message": f"Không tìm thấy ticket {ticket_id}"},
        )

    # 1. PDPA Check: Chặn tra cứu chéo ticket của khách khác
    customer_id = ticket.get("customer_id") or ticket.get("authenticated_user_id")
    if customer_id != authenticated_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "NOT_OWNER", "message": "Bạn không có quyền xem thông tin ticket này"},
        )

    state = ticket.get("state", TicketState.NEW.value)
    clause_code = ticket.get("clause_code")
    citation_customer = None

    if clause_code:
        try:
            pol = resolve_policy(clause_code, _policy_timestamp(ticket))
            citation_customer = pol.citation_customer
        except Exception:
            citation_customer = None

    if state == TicketState.NO_ACTION_NEEDED.value:
        state_label = citation_customer or "Yêu cầu đã được xử lý theo quy định chính sách."
    else:
        state_label = customer_state_label(state)

    if state == "CLOSED" and ticket.get("classification") == "tranh_chap_dan_su":
        state_label = "Chuyên viên đã đóng hồ sơ hỗ trợ. Không phát sinh chuyển tiền khi đóng hồ sơ."
    state_label = _enforce_refund_guardrail(state_label, state, ticket_id)

    activity_logs = get_activity_logs(ticket_id)
    timeline = [
        {"action": log.action, "timestamp": log.timestamp}
        for log in activity_logs
        if log.action in _CUSTOMER_VISIBLE_ACTIONS
    ]

    proposal = ticket.get("proposal")
    proposal_id = proposal.get("proposal_id") if isinstance(proposal, dict) else None

    return {
        "response_message": _current_response_message(ticket, state),
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "category": ticket.get("category", "tru_tien_hai_lan"),
        "classification": ticket.get("classification"),
        "state": state,
        "state_label": state_label,
        "clause_code": clause_code,
        "citation": citation_customer,
        "appeal_count": ticket.get("appeal_count", 0),
        "evidence": ticket.get("evidence", []),
        "timeline": timeline,
        "sla_deadline": ticket.get("sla_deadline"),
        "proposal_id": proposal_id,
        "created_at": ticket.get("created_at"),
        "updated_at": ticket.get("updated_at"),
    }


@router.post("/tickets/{ticket_id}/appeal")
async def appeal_rejected_ticket(
    ticket_id: str,
    authenticated_user_id: Annotated[str, Depends(_ticket_customer_identity)],
) -> dict:
    """POST /tickets/{ticket_id}/appeal: Khách khiếu nại lại quyết định từ chối (Tối đa 1 lần)."""
    ticket = ticket_repo.get_ticket(ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "TICKET_NOT_FOUND", "message": f"Không tìm thấy ticket {ticket_id}"},
        )

    # 1. PDPA Check
    customer_id = ticket.get("customer_id") or ticket.get("authenticated_user_id")
    if customer_id != authenticated_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "NOT_OWNER", "message": "Bạn không có quyền khiếu nại ticket này"},
        )

    # 2. Ràng buộc: Ticket phải đang ở REJECTED
    if ticket.get("state") != TicketState.REJECTED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error_code": "NOT_REJECTED", "message": "Chỉ có thể khiếu nại lại đối với ticket bị từ chối"},
        )

    # 3. Ràng buộc: Giới hạn tối đa 1 lần khiếu nại lại
    appeal_count = ticket.get("appeal_count", 0)
    if appeal_count >= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error_code": "APPEAL_LIMIT_REACHED", "message": "Bạn đã hết lượt khiếu nại lại cho ticket này"},
        )

    # 4. Tạo proposal mới tăng recommended_tier lên 1 cấp
    old_proposal = ticket.get("proposal", {})
    registered_proposal = get_proposal_by_ticket(ticket_id)
    old_tier = (registered_proposal.recommended_tier if registered_proposal else None) or old_proposal.get(
        "recommended_tier", "L1"
    )
    tier_order = ["L1", "L2", "L3", "L4"]
    current_idx = tier_order.index(old_tier) if old_tier in tier_order else 0
    new_tier = tier_order[min(current_idx + 1, 3)]

    new_proposal_id = f"RP-APPEAL-{ticket_id}"
    if registered_proposal is not None:
        appealed_proposal = registered_proposal.model_copy(
            deep=True,
            update={
                "proposal_id": new_proposal_id,
                "superseded_proposal_id": registered_proposal.proposal_id,
                "rejected_at_tier": old_tier,
                "recommended_tier": new_tier,
                "status": ProposalStatus.AWAITING_APPROVAL,
                "created_at": datetime.now(UTC).isoformat(),
            },
        )
        register_proposal(appealed_proposal)
        new_proposal = appealed_proposal.model_dump(mode="json")
    else:
        # Compatibility for imported demo tickets that only contain a proposal summary.
        new_proposal = {
            **old_proposal,
            "proposal_id": new_proposal_id,
            "superseded_proposal_id": old_proposal.get("proposal_id"),
            "rejected_at_tier": old_tier,
            "recommended_tier": new_tier,
            "status": ProposalStatus.AWAITING_APPROVAL.value,
        }

    ticket["proposal"] = new_proposal
    ticket["appeal_count"] = appeal_count + 1

    res = transition_state(ticket, TicketState.PENDING_APPROVAL, reason="Khách gửi yêu cầu khiếu nại lại quyết định")
    ticket["state"] = res["state"]
    ticket_repo.save_ticket(ticket_id, ticket)

    log_activity(
        ticket_id=ticket_id,
        actor="CUSTOMER",
        action="SUBMIT_APPEAL",
        input_data={"old_proposal_id": old_proposal.get("proposal_id"), "new_tier": new_tier},
        output_summary=f"Khiếu nại lại thành công, tạo proposal {new_proposal_id} nâng tier lên {new_tier}",
    )

    return {
        "message": "Gửi yêu cầu khiếu nại lại thành công",
        "ticket_id": ticket_id,
        "state": TicketState.PENDING_APPROVAL.value,
        "new_proposal_id": new_proposal_id,
        "recommended_tier": new_tier,
    }


def _authorise_audit_reader(
    authorization: str | None,
    x_user_id: str | None,
) -> str:
    """Audit trail chứa toàn bộ vết quyết định — chỉ vai trò giám sát được đọc.

    Đường chính là staff session token của cấp L4 hoặc security_officer. Header
    ``X-User-Id`` kiểu ``admin_*`` chỉ còn hiệu lực trong môi trường test.
    """
    from src.middleware.rbac import ROLE_LEVELS, resolve_approver_credential
    from src.services.approval_service import get_approver

    if os.getenv("TESTING", "false").lower() == "true" and x_user_id:
        if not x_user_id.startswith("admin_"):
            raise _http_error(status.HTTP_403_FORBIDDEN, "INSUFFICIENT_ROLE", "Chỉ admin được xem audit trail")
        return x_user_id

    credential = resolve_approver_credential(authorization)
    approver = get_approver(credential) if credential else None
    if approver is None:
        raise _http_error(status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED_APPROVER", "Cần đăng nhập cổng nhân viên")
    if ROLE_LEVELS.get(approver.role.value, 0) < ROLE_LEVELS["staff_l4"]:
        raise _http_error(
            status.HTTP_403_FORBIDDEN,
            "INSUFFICIENT_ROLE",
            "Chỉ cấp L4 hoặc bộ phận an ninh được xem audit trail",
        )
    return approver.approver_id


@router.get("/tickets/{ticket_id}/audit")
async def get_ticket_audit_trail(
    ticket_id: str,
    authorization: Annotated[str | None, Header()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> dict:
    """GET /tickets/{ticket_id}/audit: Màn S9 - Tra cứu toàn bộ vết Audit Trail."""
    _authorise_audit_reader(authorization, x_user_id)
    ticket = ticket_repo.get_ticket(ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "TICKET_NOT_FOUND", "message": f"Không tìm thấy ticket {ticket_id}"},
        )

    logs = get_activity_logs(ticket_id)

    return {
        "ticket_id": ticket_id,
        "total_events": len(logs),
        "audit_trail": [
            {
                "log_id": log.log_id,
                "actor": log.actor,
                "action": log.action,
                "input_hash": log.input_hash,
                "output_summary": log.output_summary,
                "approval_id": log.approval_id,
                "timestamp": log.timestamp,
            }
            for log in logs
        ],
    }

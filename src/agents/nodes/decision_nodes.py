"""Deterministic LangGraph nodes implementing the approved workflow matrix."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any

from src.agents.facts import (
    FactSourceError,
    LazyFacts,
    facts_from_duplicate,
    facts_from_fraud_signal,
    facts_from_partner_bank,
    facts_from_ticket,
    facts_from_transaction_status,
)
from src.agents.interpreter import Outcome, WorkflowVersion, evaluate, get_workflow
from src.agents.state import AgentState, ProposalStatus, TicketState
from src.agents.tools.check_duplicate_transaction import check_duplicate_transaction
from src.agents.tools.check_fraud_signal import check_fraud_signal
from src.agents.tools.check_partner_bank_status import check_partner_bank_status
from src.agents.tools.escalate_to_human import escalate_to_human
from src.agents.tools.get_transaction_history import get_transaction_history
from src.agents.tools.get_transaction_status import get_transaction_status
from src.services.logging_service import log_activity
from src.services.state_machine import transition_state


def fetch_transaction_status(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """Call the real transaction-status tool."""
    return get_transaction_status.invoke({"tx_id": tx_id, "authenticated_user_id": authenticated_user_id})


def fetch_transaction_history(
    account_id: str,
    time_range: dict[str, str],
    authenticated_user_id: str,
) -> dict[str, Any]:
    """Call the real transaction-history tool."""
    return get_transaction_history.invoke(
        {
            "account_id": account_id,
            "time_range": time_range,
            "authenticated_user_id": authenticated_user_id,
        }
    )


def fetch_duplicate_transaction(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """Call the real duplicate-detection tool."""
    return check_duplicate_transaction.invoke({"tx_id": tx_id, "authenticated_user_id": authenticated_user_id})


def fetch_partner_bank_status(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """Call the controlled partner-bank tool."""
    return check_partner_bank_status.invoke(
        {
            "tx_id": tx_id,
            "authenticated_user_id": authenticated_user_id,
        }
    )


def fetch_fraud_signal(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """Call the deterministic fraud-signal tool."""
    return check_fraud_signal.invoke({"tx_id": tx_id, "authenticated_user_id": authenticated_user_id})


def fetch_human_escalation(ticket_id: str, reason: str) -> dict[str, Any]:
    """Call the controlled human-escalation tool."""
    return escalate_to_human.invoke({"ticket_id": ticket_id, "reason": reason})


def _history_window(created_at: str) -> dict[str, str]:
    center = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    return {
        "from": (center - timedelta(minutes=10)).isoformat(),
        "to": (center + timedelta(minutes=10)).isoformat(),
    }


def _partner_sla_deadline(sla_days: int = 30, start: datetime | None = None) -> str:
    cursor = start or datetime.now(UTC)
    remaining = sla_days
    while remaining:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            remaining -= 1
    return cursor.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _tool_summary(tool_name: str, result: dict[str, Any]) -> str:
    if "error_code" in result:
        return f"error_code={result['error_code']}"
    if tool_name == "get_transaction_status":
        return f"status={result.get('status')}"
    if tool_name == "get_transaction_history":
        return f"result_count={len(result.get('transactions', []))}"
    if tool_name == "check_duplicate_transaction":
        return (
            f"duplicate_confirmed={result.get('duplicate_confirmed')};"
            f"matched_tx_id={result.get('matched_tx_id')};"
            f"duplicate_amount={result.get('duplicate_amount')};"
            f"time_gap_seconds={result.get('time_gap_seconds')};"
            f"source={result.get('source')}"
        )
    if tool_name == "check_partner_bank_status":
        return f"partner_status={result.get('partner_status')}"
    if tool_name == "check_fraud_signal":
        return f"risk_score={result.get('risk_score')};fraud_flag={result.get('fraud_flag')}"
    return f"state={result.get('state')}"


def _run_tool(
    state: dict[str, Any],
    tool_name: str,
    invocation: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    result = invocation()
    summary = _tool_summary(tool_name, result)
    timestamp = datetime.now(UTC).isoformat()
    input_hash = sha256(f"{tool_name}\x1f{state.get('ticket_id')}\x1f{state.get('tx_id')}".encode()).hexdigest()
    event = {
        "timestamp": timestamp,
        "actor": "AI_AGENT",
        "action": "tool_call",
        "tool_name": tool_name,
        "input_hash": input_hash,
        "output_summary": summary,
    }
    state["activity_logs"] = [*state.get("activity_logs", []), event]
    log_activity(
        action=f"tool.{tool_name}",
        ticket_id=state.get("ticket_id"),
        actor="AI_AGENT",
        input_hash=input_hash,
        output_summary=summary,
        timestamp=timestamp,
    )
    return result


def _transition(state: dict[str, Any], target: TicketState, reason: str) -> None:
    transition = transition_state(state, target, reason=reason)
    state.update(transition)


def _record_classification(state: dict[str, Any]) -> None:
    event = {
        "timestamp": datetime.now(UTC).isoformat(),
        "actor": "AI_AGENT",
        "action": "classification",
        "classification": state.get("classification"),
        "clause_code": state.get("clause_code"),
    }
    state["activity_logs"] = [*state.get("activity_logs", []), event]
    log_activity(
        action="classification",
        ticket_id=state.get("ticket_id"),
        actor="AI_AGENT",
        classification=state.get("classification"),
        clause_code=state.get("clause_code"),
    )


def _classify(
    state: dict[str, Any],
    *,
    classification: str,
    clause_code: str,
    target: TicketState,
    hitl_required: bool = False,
    evidence: list[str] | None = None,
    reason: str,
) -> dict[str, Any]:
    state.update(
        classification=classification,
        clause_code=clause_code,
        hitl_required=hitl_required,
        evidence=list(evidence or []),
    )
    _record_classification(state)
    _transition(state, target, reason)
    return state


def _secure_tool_error(state: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    error_code = str(result.get("error_code", "TOOL_ERROR"))
    state["error"] = f"{error_code}: {result.get('message', '')}"
    if state.get("state") == TicketState.INVESTIGATING.value:
        _transition(state, TicketState.NO_ACTION_NEEDED, "Dừng điều tra do lỗi truy cập dữ liệu")
        _transition(state, TicketState.CLOSED, "Đóng ticket lỗi mà không để lộ dữ liệu")
    return state


def _handle_transaction_error(state: dict[str, Any], result: dict[str, Any]) -> dict[str, Any] | None:
    error_code = str(result.get("error_code", "")).upper()
    if not error_code:
        return None
    if error_code == "TX_NOT_FOUND":
        state["tx_info"] = result
        return _classify(
            state,
            classification="du_lieu_khong_khop",
            clause_code="SOP-INV-NOTFOUND",
            target=TicketState.NO_ACTION_NEEDED,
            reason="Không tìm thấy giao dịch phù hợp",
        )
    return _secure_tool_error(state, result)


def _create_proposal(
    state: dict[str, Any],
    *,
    amount: int | float,
    option: str,
    evidence: list[str],
    clause_code: str,
) -> dict[str, Any] | None:
    if amount > 0 and not evidence:
        raise ValueError("MISSING_EVIDENCE")
    if not clause_code:
        raise ValueError("MISSING_CLAUSE")

    tx_id = str(state.get("tx_id") or "")
    authenticated_user_id = str(state.get("authenticated_user_id") or "")
    fraud_info = _run_tool(
        state,
        "check_fraud_signal",
        lambda: fetch_fraud_signal(tx_id, authenticated_user_id),
    )
    state["fraud_info"] = fraud_info
    if "error_code" in fraud_info:
        _secure_tool_error(state, fraud_info)
        return None

    risk_score = fraud_info.get("risk_score")
    fraud_flag = fraud_info.get("fraud_flag")
    if risk_score not in {"low", "medium", "high"} or fraud_flag not in {"none", "suspected", "confirmed"}:
        raise ValueError("MISSING_RISK_SIGNAL")

    tx_info = state.get("tx_info") or {}
    required_tx_fields = {"tx_id", "status", "amount", "money_deducted", "created_at"}
    if not required_tx_fields.issubset(tx_info):
        raise ValueError("MISSING_TRANSACTION_SNAPSHOT")
    txn_snapshot = {
        "transaction_id": tx_info["tx_id"],
        "status": tx_info["status"],
        "amount": tx_info["amount"],
        "money_deducted": tx_info["money_deducted"],
        "updated_at": tx_info["created_at"],
    }

    proposal = {
        "proposal_id": f"RP-{uuid.uuid4().hex[:6].upper()}",
        "ticket_id": state.get("ticket_id"),
        "amount": amount,
        "option": option,
        "risk_score": risk_score,
        "fraud_flag": fraud_flag,
        "clause_code": clause_code,
        "txn_snapshot": txn_snapshot,
        "status": ProposalStatus.DRAFT.value,
        "evidence": list(evidence),
        "created_by": "AI_AGENT",
    }
    state["proposal"] = proposal
    state["evidence"] = list(evidence)
    proposal_event = {
        "timestamp": datetime.now(UTC).isoformat(),
        "actor": "AI_AGENT",
        "action": "propose_resolution",
        "tool_name": "propose_resolution",
        "output_summary": f"proposal_id={proposal['proposal_id']};status={ProposalStatus.DRAFT.value}",
        "risk_score": risk_score,
        "fraud_flag": fraud_flag,
        "clause_code": clause_code,
    }
    state["activity_logs"] = [
        *state.get("activity_logs", []),
        proposal_event,
    ]
    log_activity(
        action="tool.propose_resolution",
        ticket_id=state.get("ticket_id"),
        actor="AI_AGENT",
        proposal_id=proposal["proposal_id"],
        output_summary=proposal_event["output_summary"],
        risk_score=risk_score,
        fraud_flag=fraud_flag,
        clause_code=clause_code,
    )
    return proposal


def _require_refund_context(state: dict[str, Any]) -> None:
    """Bảng D không suy diễn và không cấp giá trị mặc định cho lời khai của khách.

    Đây không phải một rule: form schema là thứ tầng API validate (`400` khi
    `category = hoan_tien` thiếu field). Guard ở đây chỉ chặn ca lọt qua bằng
    đường khác — engine chạy lại từ store cũ chẳng hạn.
    """
    form_data = state.get("form_data") or {}
    if "merchant_type" not in form_data or "service_delivered" not in form_data:
        raise ValueError("MISSING_REFUND_CONTEXT")
    if not isinstance(form_data["service_delivered"], bool):
        raise ValueError("MISSING_REFUND_CONTEXT")


def _load_transaction_history(
    state: dict[str, Any],
    tx_info: dict[str, Any],
    authenticated_user_id: str,
) -> dict[str, Any] | None:
    """Tra lịch sử ±10 phút quanh giao dịch, phần tiền điều tra riêng của bảng C.

    `tx_history` không phải fact — không rule nào đọc nó — nên nó nằm ở node
    chứ không nằm trong bảng rule. Nó là ngữ cảnh cho người duyệt.
    """
    account_id = state.get("account_id") or (state.get("form_data") or {}).get("account_id")
    if not (account_id and tx_info.get("created_at")):
        return None

    history_info = _run_tool(
        state,
        "get_transaction_history",
        lambda: fetch_transaction_history(
            str(account_id),
            _history_window(str(tx_info["created_at"])),
            authenticated_user_id,
        ),
    )
    if "error_code" in history_info:
        return _secure_tool_error(state, history_info)
    state["tx_history"] = history_info.get("transactions", [])
    return None


def _build_facts(
    state: dict[str, Any],
    tx_info: dict[str, Any],
    authenticated_user_id: str,
) -> LazyFacts:
    """Fact dict cho một ticket: fact ticket và giao dịch nạp sẵn, fact tool nạp khi cần.

    Rule nào đọc fact nào thì tool sinh ra fact đó mới chạy — người viết rule
    không chỉ định tool (§2 của DSL). Nhờ vậy thêm một nhánh đọc
    `partner_status` là tự khắc có lời gọi `check_partner_bank_status`, không
    phải sửa node.
    """
    tx_id = str(state.get("tx_id") or "")

    def _load_partner() -> dict[str, Any]:
        partner_info = _run_tool(
            state,
            "check_partner_bank_status",
            lambda: fetch_partner_bank_status(tx_id, authenticated_user_id),
        )
        state["partner_status_info"] = partner_info
        error_code = partner_info.get("error_code")
        if error_code and error_code != "PARTNER_TIMEOUT":
            raise FactSourceError("check_partner_bank_status", partner_info)
        return facts_from_partner_bank(partner_info)

    def _load_duplicate() -> dict[str, Any]:
        duplicate_info = _run_tool(
            state,
            "check_duplicate_transaction",
            lambda: fetch_duplicate_transaction(tx_id, authenticated_user_id),
        )
        state["duplicate_info"] = duplicate_info
        if "error_code" in duplicate_info:
            raise FactSourceError("check_duplicate_transaction", duplicate_info)
        return facts_from_duplicate(duplicate_info)

    def _load_fraud() -> dict[str, Any]:
        fraud_info = _run_tool(
            state,
            "check_fraud_signal",
            lambda: fetch_fraud_signal(tx_id, authenticated_user_id),
        )
        if (
            state.get("category") == "chuyen_nham"
            and state.get("reason_code") == "suspected_scam"
            and fraud_info.get("fraud_flag") == "none"
        ):
            fraud_info = {**fraud_info, "fraud_flag": "suspected", "risk_score": "medium"}
        state["fraud_info"] = fraud_info
        if "error_code" in fraud_info:
            raise FactSourceError("check_fraud_signal", fraud_info)
        return facts_from_fraud_signal(fraud_info)

    known = {**facts_from_ticket(state), **facts_from_transaction_status(tx_info)}
    return LazyFacts(
        known,
        {
            "partner_status": _load_partner,
            "partner_reference": _load_partner,
            "duplicate_confirmed": _load_duplicate,
            "duplicate_amount": _load_duplicate,
            "matched_tx_id": _load_duplicate,
            "time_gap_seconds": _load_duplicate,
            "source": _load_duplicate,
            "risk_score": _load_fraud,
            "fraud_flag": _load_fraud,
        },
    )


def _record_decision_trace(
    state: dict[str, Any],
    workflow: WorkflowVersion,
    outcome: Outcome,
    facts: LazyFacts,
) -> None:
    """Ghi `{workflow_version_id, rule_id, fact_dict, outcome}` cho mỗi lượt chạy.

    Vừa là audit, vừa là đầu vào replay của backtest: không có nó thì không
    trả lời được câu "bản rule mới đổi kết quả của những ticket nào".
    """
    trace = {
        "workflow_version_id": workflow.version_id,
        "workflow_semver": workflow.semver,
        "rule_id": outcome.rule_id,
        "fact_dict": facts.materialized(),
        "facts_read": facts.resolved(),
        "outcome": outcome.as_trace(),
    }
    state["decision_trace"] = trace
    log_activity(
        action="decision_trace",
        ticket_id=state.get("ticket_id"),
        actor="AI_AGENT",
        input_data=trace["fact_dict"],
        output_summary=(
            f"workflow_version_id={workflow.version_id};rule_id={outcome.rule_id};"
            f"classification={outcome.classification};target_state={outcome.target_state}"
        ),
    )


def _apply_outcome(
    state: dict[str, Any],
    workflow: WorkflowVersion,
    outcome: Outcome,
    facts: LazyFacts,
) -> dict[str, Any]:
    """Thực thi phần tác dụng phụ của một outcome. Interpreter không làm gì trong này."""
    evidence = list(outcome.evidence)

    if outcome.creates_proposal:
        proposal = _create_proposal(
            state,
            amount=outcome.amount,
            option=str(outcome.option),
            evidence=evidence,
            clause_code=outcome.clause_code,
        )
        if proposal is None:
            return state

    if outcome.sla_days is not None:
        state["sla_deadline"] = _partner_sla_deadline(outcome.sla_days)

    if outcome.escalate_reason:
        _run_tool(
            state,
            "escalate_to_human",
            lambda: fetch_human_escalation(str(state.get("ticket_id")), str(outcome.escalate_reason)),
        )

    _record_decision_trace(state, workflow, outcome, facts)

    return _classify(
        state,
        classification=outcome.classification,
        clause_code=outcome.clause_code,
        target=TicketState(outcome.target_state),
        hitl_required=outcome.hitl_required,
        evidence=evidence,
        reason=outcome.reason,
    )


async def verify_identity_node(state: AgentState) -> dict[str, Any]:
    """Verify identity and bypass the matrix for ``reason_code=khac``."""
    working: dict[str, Any] = dict(state)
    working["activity_logs"] = list(state.get("activity_logs", []))
    if working.get("state", TicketState.NEW.value) == TicketState.NEW.value:
        _transition(working, TicketState.VERIFYING_IDENTITY, "Bắt đầu xác thực danh tính")

    if not (working.get("form_data") or {}).get("otp_verified", False):
        # Ở bước tiếp nhận, xác thực hỏng nghĩa là khách chưa qua OTP → đóng ticket.
        # Nhưng khi engine điều tra lại một ticket đã tiếp nhận từ trước, ma trận
        # chuyển trạng thái không cho INVESTIGATING đi thẳng sang CLOSED, và đóng
        # hồ sơ hợp lệ của khách cũng là sai. Ca đó chuyển cho người xem xét.
        at_intake = working.get("state") in {
            TicketState.NEW.value,
            TicketState.VERIFYING_IDENTITY.value,
        }
        if at_intake:
            _transition(working, TicketState.CLOSED, "Xác thực danh tính thất bại")
            working["error"] = "Xác thực danh tính không hợp lệ (OTP FAIL)"
        else:
            _transition(
                working,
                TicketState.PENDING_HUMAN_REVIEW,
                "Thiếu ngữ cảnh xác thực khi điều tra lại; chuyển chuyên viên xem xét",
            )
        return working

    if working.get("category") == "other_problem" or working.get("reason_code") in {"khac", "other", "manual_review"}:
        working.update(
            classification="can_nhan_vien_xem_xet",
            clause_code="SOP-HUMAN-REVIEW",
            hitl_required=False,
        )
        _transition(working, TicketState.PENDING_HUMAN_REVIEW, "Lý do Khác cần nhân viên phân loại")
        return working

    # Node phải chạy lại được trên ticket đã ở INVESTIGATING: chuyên viên phân
    # loại lại ca S8 rồi trả về engine, và INVESTIGATING → INVESTIGATING không
    # nằm trong ma trận chuyển trạng thái.
    if working.get("state") != TicketState.INVESTIGATING.value:
        _transition(working, TicketState.INVESTIGATING, "Xác thực danh tính thành công")
    return working


async def investigate_and_classify_node(state: AgentState) -> dict[str, Any]:
    """Execute workflow tables A-D with deterministic, source-grounded decisions."""
    working: dict[str, Any] = dict(state)
    working["activity_logs"] = list(state.get("activity_logs", []))
    category = str(working.get("category") or "")
    tx_id = str(working.get("tx_id") or "")
    authenticated_user_id = str(working.get("authenticated_user_id") or "")

    if working.get("category") == "other_problem" or working.get("reason_code") in {"khac", "other", "manual_review"}:
        return _classify(
            working,
            classification="can_nhan_vien_xem_xet",
            clause_code="SOP-HUMAN-REVIEW",
            target=TicketState.PENDING_HUMAN_REVIEW,
            reason="Lý do Khác cần nhân viên phân loại",
        )

    tx_info = _run_tool(
        working,
        "get_transaction_status",
        lambda: fetch_transaction_status(tx_id, authenticated_user_id),
    )
    working["tx_info"] = tx_info
    handled_error = _handle_transaction_error(working, tx_info)
    if handled_error is not None:
        return handled_error

    # Bản đã gán cho ticket, không phải bản đang ACTIVE (ADR-004). Ticket cũ
    # chưa có cột này thì rơi về bản ACTIVE — đúng hành vi trước khi có cột.
    workflow = get_workflow(working.get("workflow_version_id"))
    if category not in workflow.rules_by_category:
        working["error"] = "Category khiếu nại không hợp lệ"
        _transition(working, TicketState.NO_ACTION_NEEDED, f"Category không hỗ trợ: {category}")
        _transition(working, TicketState.CLOSED, "Đóng ticket có category không hợp lệ")
        return working

    if category == "hoan_tien":
        _require_refund_context(working)

    if category == "tru_tien_hai_lan":
        history_error = _load_transaction_history(working, tx_info, authenticated_user_id)
        if history_error is not None:
            return history_error

    facts = _build_facts(working, tx_info, authenticated_user_id)
    try:
        outcome = evaluate(workflow, category, facts)
    except FactSourceError as signal:
        return _secure_tool_error(working, signal.result)

    return _apply_outcome(working, workflow, outcome, facts)


async def guardrail_and_hitl_node(state: AgentState) -> dict[str, Any]:
    """Enforce that every financial proposal stops at human approval."""
    working: dict[str, Any] = dict(state)
    working["activity_logs"] = list(state.get("activity_logs", []))
    proposal = working.get("proposal")
    if not proposal:
        return working
    if not working.get("hitl_required") or working.get("state") != TicketState.PROPOSED.value:
        raise ValueError("PROPOSAL_WITHOUT_HITL")
    if not all(proposal.get(field) for field in ("risk_score", "fraud_flag", "clause_code")):
        raise ValueError("MISSING_RISK_SIGNAL_OR_CLAUSE")

    proposal = dict(proposal)
    proposal["status"] = ProposalStatus.AWAITING_APPROVAL.value
    working["proposal"] = proposal
    approval_event = {
        "timestamp": datetime.now(UTC).isoformat(),
        "actor": "AI_AGENT",
        "action": "request_human_approval",
        "tool_name": "request_human_approval",
        "proposal_id": proposal["proposal_id"],
        "output_summary": f"status={ProposalStatus.AWAITING_APPROVAL.value}",
    }
    working["activity_logs"] = [*working.get("activity_logs", []), approval_event]
    log_activity(
        action="tool.request_human_approval",
        ticket_id=working.get("ticket_id"),
        actor="AI_AGENT",
        proposal_id=proposal["proposal_id"],
        output_summary=approval_event["output_summary"],
    )
    _transition(working, TicketState.PENDING_APPROVAL, "request_human_approval: chờ nhân viên đúng cấp duyệt")
    return working

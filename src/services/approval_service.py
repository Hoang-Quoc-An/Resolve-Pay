"""Service xử lý định tuyến phê duyệt, quy trình duyệt cấp, thực thi an toàn, persistence & SLA (NV3/NV4)."""

import json
import logging
import os
import threading
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, Text, select
from sqlalchemy.exc import SQLAlchemyError

from src.agents.state import ProposalStatus, RiskScore, TicketState
from src.middleware.rbac import can_approve_tier, can_view_queue_tier, verify_approver_role
from src.models.approval import (
    ApprovalChain,
    ApprovalDecision,
    ApprovalQueueResponse,
    ApprovalTier,
    Approver,
    ApproverRole,
    ExecuteProposalResponse,
    ProposalApprovalResponse,
    ProposalQueueItem,
)
from src.models.customer import Customer
from src.models.schemas import RefundProposal
from src.models.transaction import (
    Account,
    AccountStatus,
    AccountType,
    Transaction,
    TransactionStatus,
)
from src.services.business_days import add_business_days
from src.services.db import SessionLocal, engine
from src.services.ledger_service import (
    InsufficientFundingError,
    has_refund_journal,
    post_refund,
)
from src.services.logging_service import get_activity_logs, log_activity
from src.services.state_machine import is_valid_transition, ticket_repo, transition_state

logger = logging.getLogger(__name__)

# File Paths
DATA_DIR = Path(__file__).parent.parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SEED_APPROVERS_FILE = DATA_DIR / "seed_approvers.json"
SEED_PROPOSALS_FILE = DATA_DIR / "seed_proposals.json"

# Thread Lock cho Duyệt Kép L4 & Safe Execution chống Race Condition
_approval_lock = threading.RLock()

# In-memory DB stores
_proposals_db: dict[str, RefundProposal] = {}
_approval_chains_db: list[ApprovalChain] = []
_approvers_db: dict[str, Approver] = {}
_idempotency_store: dict[str, ExecuteProposalResponse] = {}
_sla_breached_set: set[str] = set()
_execution_failed_counts: dict[str, int] = {}


# Persistence R3 chạy trên chính DATABASE_URL của ứng dụng (SQLite local hoặc
# PostgreSQL/Supabase khi deploy). Trước đây khối này ghi thẳng vào file SQLite
# cạnh source; trên hạ tầng có filesystem tạm thời, mỗi lần restart sẽ mất toàn
# bộ proposal và chuỗi phê duyệt đã ghi.
_r3_metadata = MetaData()

refund_proposals_table = Table(
    "refund_proposals",
    _r3_metadata,
    Column("proposal_id", String, primary_key=True),
    Column("ticket_id", String),
    Column("amount", Float),
    Column("option", String),
    Column("risk_score", String),
    Column("fraud_flag", String),
    Column("clause_code", String),
    Column("txn_snapshot", Text),
    Column("recommended_tier", String),
    Column("sla_deadline", String),
    Column("status", String),
    Column("evidence", Text),
    Column("created_by", String),
    Column("created_at", String),
)

routing_events_table = Table(
    "proposal_routing_events",
    _r3_metadata,
    Column("id", Integer, primary_key=True),
    Column("proposal_id", String, nullable=False, index=True),
    Column("kind", String, nullable=False),
    Column("tier", String, nullable=False),
    Column("reasons", Text, nullable=False),
    Column("param_version_id", String),
    Column("created_at", String, nullable=False),
)


approval_chains_table = Table(
    "approval_chains",
    _r3_metadata,
    Column("approval_id", String, primary_key=True),
    Column("proposal_id", String),
    Column("tier", String),
    Column("approver_id", String),
    Column("decision", String),
    Column("note", Text),
    Column("amount_before", Float),
    Column("amount_after", Float),
    Column("decided_at", String),
)

idempotency_records_table = Table(
    "idempotency_records",
    _r3_metadata,
    Column("idempotency_key", String, primary_key=True),
    Column("response_json", Text),
)


def _enum_value(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _init_persistence_tables() -> None:
    """Tạo các bảng persistence R3 trên database đang cấu hình."""
    try:
        _r3_metadata.create_all(engine, checkfirst=True)
    except SQLAlchemyError as exc:
        logger.warning("Không khởi tạo được bảng persistence phê duyệt: %s", exc)


_init_persistence_tables()


def _upsert(
    table: Table,
    values: dict,
    index_elements: list[str],
    update_columns: list[str] | None,
    routing_event: dict | None = None,
) -> None:
    """Chạy INSERT ... ON CONFLICT trên cả SQLite lẫn PostgreSQL."""
    dialect = engine.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert

    statement = dialect_insert(table).values(**values)
    if update_columns:
        statement = statement.on_conflict_do_update(
            index_elements=index_elements,
            set_={column: getattr(statement.excluded, column) for column in update_columns},
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=index_elements)

    with engine.begin() as connection:
        connection.execute(statement)
        if routing_event:
            connection.execute(
                routing_events_table.insert().values(
                    **routing_event,
                    proposal_id=values["proposal_id"],
                    tier=values["recommended_tier"],
                    created_at=datetime.now(UTC).isoformat(),
                )
            )


def _save_proposal_to_db(proposal: RefundProposal, routing_event: dict | None = None) -> None:
    """Lưu 1 proposal vào database persistent."""
    try:
        _upsert(
            refund_proposals_table,
            {
                "proposal_id": proposal.proposal_id,
                "ticket_id": proposal.ticket_id,
                "amount": proposal.amount,
                "option": proposal.option,
                "risk_score": _enum_value(proposal.risk_score),
                "fraud_flag": _enum_value(proposal.fraud_flag),
                "clause_code": proposal.clause_code,
                "txn_snapshot": json.dumps(proposal.txn_snapshot) if proposal.txn_snapshot else None,
                "recommended_tier": proposal.recommended_tier,
                "sla_deadline": proposal.sla_deadline,
                "status": _enum_value(proposal.status),
                "evidence": json.dumps(proposal.evidence),
                "created_by": proposal.created_by,
                "created_at": proposal.created_at,
            },
            index_elements=["proposal_id"],
            update_columns=["amount", "recommended_tier", "sla_deadline", "status", "txn_snapshot"],
            routing_event=routing_event,
        )
    except SQLAlchemyError as exc:
        logger.warning("Không lưu được proposal %s: %s", proposal.proposal_id, exc)


def _save_chain_to_db(chain: ApprovalChain) -> None:
    """Lưu 1 lượt approval_chain append-only vào database."""
    try:
        _upsert(
            approval_chains_table,
            {
                "approval_id": chain.approval_id,
                "proposal_id": chain.proposal_id,
                "tier": _enum_value(chain.tier),
                "approver_id": chain.approver_id,
                "decision": _enum_value(chain.decision),
                "note": chain.note,
                "amount_before": chain.amount_before,
                "amount_after": chain.amount_after,
                "decided_at": chain.decided_at,
            },
            index_elements=["approval_id"],
            update_columns=None,
        )
    except SQLAlchemyError as exc:
        logger.warning("Không lưu được approval chain %s: %s", chain.approval_id, exc)


def _save_idempotency_to_db(key: str, response: ExecuteProposalResponse) -> None:
    """Lưu kết quả idempotency vào database."""
    try:
        _upsert(
            idempotency_records_table,
            {"idempotency_key": key, "response_json": response.model_dump_json()},
            index_elements=["idempotency_key"],
            update_columns=["response_json"],
        )
    except SQLAlchemyError as exc:
        logger.warning("Không lưu được idempotency record %s: %s", key, exc)


def load_seed_data():
    """Nạp dữ liệu từ Seed JSON và khôi phục bản ghi động từ SQLite DB khi startup."""
    with _approval_lock:
        # 1. Load Approvers từ Seed JSON
        if SEED_APPROVERS_FILE.exists():
            try:
                with open(SEED_APPROVERS_FILE, encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        appr = Approver(
                            approver_id=item["approver_id"],
                            full_name=item["full_name"],
                            role=ApproverRole(item["role"]),
                        )
                        _approvers_db[appr.approver_id] = appr
            except Exception:
                pass

        if not _approvers_db:
            _approvers_db.update(
                {
                    "nv_101": Approver(approver_id="nv_101", full_name="Nguyen Van L1", role=ApproverRole.STAFF_L1),
                    "nv_102": Approver(approver_id="nv_102", full_name="Tran Thi L2", role=ApproverRole.STAFF_L2),
                    "nv_103": Approver(approver_id="nv_103", full_name="Le Van L3", role=ApproverRole.STAFF_L3),
                    "nv_104": Approver(approver_id="nv_104", full_name="Pham Van L4_1", role=ApproverRole.STAFF_L4),
                    "nv_105": Approver(approver_id="nv_105", full_name="Hoang Thi L4_2", role=ApproverRole.STAFF_L4),
                    "nv_sec": Approver(approver_id="nv_sec", full_name="An Ninh", role=ApproverRole.SECURITY_OFFICER),
                    "nv_editor": Approver(
                        approver_id="nv_editor", full_name="Bien Tap Vien", role=ApproverRole.WORKFLOW_EDITOR
                    ),
                }
            )

        # 2. Fixture proposals are opt-in. Integrated V1 must consume proposals
        # produced by the investigation engine, never make them appear implicitly.
        if os.getenv("ENABLE_DEMO_FIXTURES", "false").lower() == "true" and SEED_PROPOSALS_FILE.exists():
            try:
                with open(SEED_PROPOSALS_FILE, encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        prop = RefundProposal(**item)
                        _proposals_db[prop.proposal_id] = prop
            except Exception:
                pass

        # 3. Khôi phục các bản ghi động đã persist trên database đang cấu hình
        try:
            with engine.connect() as connection:
                for row in connection.execute(select(refund_proposals_table)).mappings():
                    p_dict = dict(row)
                    p_dict["evidence"] = json.loads(p_dict["evidence"]) if p_dict.get("evidence") else []
                    p_dict["txn_snapshot"] = json.loads(p_dict["txn_snapshot"]) if p_dict.get("txn_snapshot") else None
                    prop = RefundProposal(**p_dict)
                    _proposals_db[prop.proposal_id] = prop

                for c_row in connection.execute(select(approval_chains_table)).mappings():
                    _approval_chains_db.append(ApprovalChain(**dict(c_row)))

                for i_row in connection.execute(select(idempotency_records_table)).mappings():
                    _idempotency_store[i_row["idempotency_key"]] = ExecuteProposalResponse(
                        **json.loads(i_row["response_json"])
                    )
        except (SQLAlchemyError, ValueError, TypeError) as exc:
            logger.warning("Không khôi phục được dữ liệu phê duyệt đã lưu: %s", exc)


load_seed_data()


def route_tier(
    amount: float,
    risk_score: str,
    velocity_count: int = 0,
    fraud_flag: str | None = None,
) -> str:
    """Hàm định tuyến cấp phê duyệt dựa trên tham số động từ WorkflowParamService và các guardrails bất biến."""
    from src.services.workflow_param_service import workflow_param_service

    return workflow_param_service.route_tier_dynamic(
        amount=amount,
        risk_score=risk_score,
        velocity_count=velocity_count,
        fraud_flag=fraud_flag,
    )


def count_velocity_30d(customer_id: str) -> int:
    """Đếm số proposal hoàn tiền của khách hàng trong 30 ngày qua."""
    count = 0
    cutoff = datetime.now(UTC) - timedelta(days=30)
    for prop in _proposals_db.values():
        ticket = ticket_repo.get_ticket(prop.ticket_id)
        if not ticket or ticket.get("customer_id") != customer_id:
            continue
        try:
            created_at = datetime.fromisoformat(str(prop.created_at).replace("Z", "+00:00"))
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            continue
        if created_at >= cutoff:
            count += 1
    return count


def get_sla_duration_for_tier(tier: str) -> tuple[int, float]:
    """Trả về (n_days, n_hours) cho từng tier: L1 (2h), L2 (4h), L3 (1d), L4 (2d)."""
    if tier == "L1":
        return 0, 2.0
    elif tier == "L2":
        return 0, 4.0
    elif tier == "L3":
        return 1, 0.0
    else:
        return 2, 0.0


def _evaluate_routing(proposal: RefundProposal, amount: float, kind: str) -> tuple[str, dict]:
    from src.services.workflow_param_service import workflow_param_service

    ticket = ticket_repo.get_ticket(proposal.ticket_id) or {}
    cid = ticket.get("customer_id")
    velocity = count_velocity_30d(cid) if cid else 0
    params, version = workflow_param_service.active_routing_params()
    decision = workflow_param_service.explain_tier(amount, proposal.risk_score, velocity, proposal.fraud_flag, params)
    return decision.tier, {"kind": kind, "param_version_id": version, "reasons": json.dumps(decision.reasons)}


def register_proposal(proposal: RefundProposal) -> None:
    """Lưu proposal vào database bộ nhớ và SQLite persistent DB."""
    with _approval_lock:
        event = None
        existing = get_proposal(proposal.proposal_id)
        if existing and not proposal.recommended_tier:
            proposal.recommended_tier = existing.recommended_tier
            proposal.param_version_id = existing.param_version_id
            proposal.sla_deadline = existing.sla_deadline
        if not proposal.recommended_tier:
            proposal.recommended_tier, event = _evaluate_routing(proposal, proposal.amount, "initial")
            proposal.param_version_id = event["param_version_id"]
        elif proposal.superseded_proposal_id and proposal.rejected_at_tier:
            if proposal.proposal_id not in _proposals_db:
                event = {
                    "kind": "appeal",
                    "reasons": json.dumps(
                        [
                            f"Khách yêu cầu xem xét lại quyết định ở {proposal.rejected_at_tier}. "
                            f"Cấp tiếp nhận khiếu nại lại là {proposal.recommended_tier}."
                        ]
                    ),
                }
        elif not proposal.param_version_id:
            from src.services.workflow_param_service import workflow_param_service

            active_rec = workflow_param_service.get_active_param_record()
            proposal.param_version_id = active_rec.param_version_id if active_rec else "default"

        if not proposal.sla_deadline:
            n_days, n_hours = get_sla_duration_for_tier(proposal.recommended_tier)
            proposal.sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)

        _proposals_db[proposal.proposal_id] = proposal
        _save_proposal_to_db(proposal, event)


def get_proposal(proposal_id: str) -> RefundProposal | None:
    """Lấy proposal theo ID."""
    return _proposals_db.get(proposal_id)


def get_proposal_by_ticket(ticket_id: str) -> RefundProposal | None:
    """Lấy proposal theo ticket_id."""
    for prop in _proposals_db.values():
        if prop.ticket_id == ticket_id:
            return prop
    return None


def get_approver(approver_id: str) -> Approver | None:
    """Lấy thông tin approver theo ID."""
    return _approvers_db.get(approver_id)


def add_approver(approver: Approver) -> None:
    """Thêm/cập nhật approver."""
    _approvers_db[approver.approver_id] = approver


def clear_approval_store() -> None:
    """Reset dữ liệu bộ nhớ (phục vụ test)."""
    with _approval_lock:
        _proposals_db.clear()
        _approval_chains_db.clear()
        _approvers_db.clear()
        _idempotency_store.clear()
        _sla_breached_set.clear()
        _execution_failed_counts.clear()

        try:
            with engine.begin() as connection:
                for table in (
                    routing_events_table,
                    refund_proposals_table,
                    approval_chains_table,
                    idempotency_records_table,
                ):
                    connection.execute(table.delete())
        except SQLAlchemyError as exc:
            logger.warning("Không xóa được dữ liệu phê duyệt đã lưu: %s", exc)

        load_seed_data()


def approve_proposal(
    proposal_id: str,
    approver_id: str,
    note: str | None = None,
) -> ProposalApprovalResponse:
    """Xử lý phê duyệt đề xuất hoàn tiền với Thread Lock bảo vệ Duyệt Kép L4."""
    with _approval_lock:
        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        if proposal.status in [ProposalStatus.APPROVED, ProposalStatus.REJECTED, ProposalStatus.EXECUTED]:
            raise HTTPException(status_code=409, detail="ALREADY_DECIDED")

        approver = get_approver(approver_id)
        if not approver:
            raise HTTPException(status_code=404, detail="APPROVER_NOT_FOUND")

        recommended_tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)
        verify_approver_role(approver.role, recommended_tier)

        if recommended_tier in [ApprovalTier.L3.value, ApprovalTier.L4.value]:
            if not note or not note.strip():
                raise HTTPException(status_code=400, detail="NOTE_REQUIRED")

        if proposal.created_by != "AI_AGENT" and proposal.created_by == approver_id:
            raise HTTPException(status_code=403, detail="CANNOT_APPROVE_OWN_PROPOSAL")

        approval_id = f"AP-{uuid.uuid4().hex[:6].upper()}"

        if recommended_tier == ApprovalTier.L4.value:
            prior_approvals = [
                chain
                for chain in _approval_chains_db
                if chain.proposal_id == proposal_id and chain.decision == ApprovalDecision.APPROVED
            ]

            if prior_approvals:
                prev_approver_id = prior_approvals[0].approver_id
                if prev_approver_id == approver_id:
                    raise HTTPException(status_code=400, detail="DUAL_APPROVAL_DIFFERENT_APPROVER_REQUIRED")

                proposal.status = ProposalStatus.APPROVED
            else:
                proposal.status = ProposalStatus.AWAITING_SECOND_APPROVAL
                n_days, n_hours = get_sla_duration_for_tier(recommended_tier)
                proposal.sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)
        else:
            proposal.status = ProposalStatus.APPROVED

        chain_entry = ApprovalChain(
            approval_id=approval_id,
            proposal_id=proposal_id,
            tier=ApprovalTier(recommended_tier),
            approver_id=approver_id,
            decision=ApprovalDecision.APPROVED,
            note=note,
            decided_at=datetime.utcnow().isoformat(),
        )
        _approval_chains_db.append(chain_entry)
        _save_chain_to_db(chain_entry)
        _save_proposal_to_db(proposal)

        ticket = ticket_repo.get_ticket(proposal.ticket_id)
        if ticket:
            if isinstance(ticket.get("proposal"), dict):
                ticket["proposal"]["status"] = proposal.status.value

            if proposal.status == ProposalStatus.APPROVED:
                curr_state = ticket.get("state", TicketState.NEW.value)
                if is_valid_transition(curr_state, TicketState.APPROVED.value):
                    res = transition_state(
                        ticket,
                        TicketState.APPROVED,
                        actor=f"HUMAN_{approver_id}",
                        reason=f"Đề xuất {proposal_id} được phê duyệt bởi {approver_id}",
                    )
                    ticket["state"] = res["state"]
                    ticket["activity_logs"] = res["activity_logs"]
            ticket_repo.save_ticket(proposal.ticket_id, ticket)

        log_activity(
            action="approve_proposal",
            ticket_id=proposal.ticket_id,
            actor=approver_id,
            input_data={"proposal_id": proposal_id, "tier": recommended_tier},
            output_summary=f"Proposal chuyển sang {proposal.status.value}",
            approval_id=approval_id,
        )

        return ProposalApprovalResponse(
            proposal_id=proposal_id,
            status=proposal.status,
            approval_id=approval_id,
        )


def reject_proposal(
    proposal_id: str,
    approver_id: str,
    reason: str,
) -> ProposalApprovalResponse:
    """Xử lý từ chối đề xuất hoàn tiền."""
    with _approval_lock:
        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        if proposal.status in [ProposalStatus.APPROVED, ProposalStatus.REJECTED, ProposalStatus.EXECUTED]:
            raise HTTPException(status_code=409, detail="ALREADY_DECIDED")

        approver = get_approver(approver_id)
        if not approver:
            raise HTTPException(status_code=404, detail="APPROVER_NOT_FOUND")

        recommended_tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)
        verify_approver_role(approver.role, recommended_tier)

        if not reason or not reason.strip():
            raise HTTPException(status_code=400, detail="REASON_REQUIRED")

        approval_id = f"AP-{uuid.uuid4().hex[:6].upper()}"
        proposal.status = ProposalStatus.REJECTED

        chain_entry = ApprovalChain(
            approval_id=approval_id,
            proposal_id=proposal_id,
            tier=ApprovalTier(recommended_tier),
            approver_id=approver_id,
            decision=ApprovalDecision.REJECTED,
            note=reason,
            decided_at=datetime.utcnow().isoformat(),
        )
        _approval_chains_db.append(chain_entry)
        _save_chain_to_db(chain_entry)
        _save_proposal_to_db(proposal)

        ticket = ticket_repo.get_ticket(proposal.ticket_id)
        if ticket:
            if isinstance(ticket.get("proposal"), dict):
                ticket["proposal"]["status"] = proposal.status.value

            curr_state = ticket.get("state", TicketState.NEW.value)
            if is_valid_transition(curr_state, TicketState.REJECTED.value):
                res = transition_state(
                    ticket,
                    TicketState.REJECTED,
                    actor=f"HUMAN_{approver_id}",
                    reason=f"Đề xuất {proposal_id} bị từ chối bởi {approver_id}: {reason}",
                )
                ticket["state"] = res["state"]
                ticket["activity_logs"] = res["activity_logs"]
            ticket_repo.save_ticket(proposal.ticket_id, ticket)

        log_activity(
            action="reject_proposal",
            ticket_id=proposal.ticket_id,
            actor=approver_id,
            input_data={"proposal_id": proposal_id, "tier": recommended_tier, "reason": reason},
            output_summary="Từ chối proposal hoàn tiền",
            approval_id=approval_id,
        )

        return ProposalApprovalResponse(
            proposal_id=proposal_id,
            status=ProposalStatus.REJECTED,
            approval_id=approval_id,
        )


def modify_proposal_amount(
    proposal_id: str,
    approver_id: str,
    new_amount: float,
    note: str,
) -> ProposalApprovalResponse:
    """Xử lý điều chỉnh số tiền hoàn trả (MODIFY_AMOUNT)."""
    with _approval_lock:
        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        if proposal.status in [ProposalStatus.APPROVED, ProposalStatus.REJECTED, ProposalStatus.EXECUTED]:
            raise HTTPException(status_code=409, detail="ALREADY_DECIDED")

        approver = get_approver(approver_id)
        if not approver:
            raise HTTPException(status_code=404, detail="APPROVER_NOT_FOUND")

        current_tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)
        verify_approver_role(approver.role, current_tier)

        if new_amount <= 0:
            raise HTTPException(status_code=422, detail="AMOUNT_OUT_OF_RANGE")

        if not note or not note.strip():
            raise HTTPException(status_code=400, detail="NOTE_REQUIRED")

        old_amount = proposal.amount
        new_tier, event = _evaluate_routing(proposal, new_amount, "amount_changed")

        if not can_approve_tier(approver.role, new_tier):
            raise HTTPException(status_code=403, detail="OVER_AUTHORITY_AMOUNT_MODIFICATION")

        proposal.amount = new_amount
        proposal.param_version_id = event["param_version_id"]
        proposal.recommended_tier = new_tier
        proposal.status = ProposalStatus.AWAITING_APPROVAL
        n_days, n_hours = get_sla_duration_for_tier(new_tier)
        proposal.sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)

        approval_id = f"AP-{uuid.uuid4().hex[:6].upper()}"
        chain_entry = ApprovalChain(
            approval_id=approval_id,
            proposal_id=proposal_id,
            tier=ApprovalTier(new_tier),
            approver_id=approver_id,
            decision=ApprovalDecision.MODIFY_AMOUNT,
            note=note,
            amount_before=old_amount,
            amount_after=new_amount,
            decided_at=datetime.utcnow().isoformat(),
        )
        _approval_chains_db.append(chain_entry)
        _save_chain_to_db(chain_entry)
        _save_proposal_to_db(proposal, event)

        log_activity(
            action="modify_proposal_amount",
            ticket_id=proposal.ticket_id,
            actor=approver_id,
            input_data={
                "proposal_id": proposal_id,
                "old_amount": old_amount,
                "new_amount": new_amount,
                "new_tier": new_tier,
            },
            output_summary=f"Điều chỉnh số tiền và định tuyến lại lên {new_tier}",
            approval_id=approval_id,
        )

        return ProposalApprovalResponse(
            proposal_id=proposal_id,
            status=proposal.status,
            approval_id=approval_id,
        )


def request_more_info(
    proposal_id: str,
    approver_id: str,
    reason: str,
) -> ProposalApprovalResponse:
    """Xử lý yêu cầu thêm thông tin (REQUEST_MORE_INFO)."""
    with _approval_lock:
        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        approver = get_approver(approver_id)
        if not approver:
            raise HTTPException(status_code=404, detail="APPROVER_NOT_FOUND")

        current_tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)
        verify_approver_role(approver.role, current_tier)

        if not reason or not reason.strip():
            raise HTTPException(status_code=400, detail="REASON_REQUIRED")

        proposal.status = ProposalStatus.INVESTIGATING
        approval_id = f"AP-{uuid.uuid4().hex[:6].upper()}"

        chain_entry = ApprovalChain(
            approval_id=approval_id,
            proposal_id=proposal_id,
            tier=ApprovalTier(current_tier),
            approver_id=approver_id,
            decision=ApprovalDecision.REQUEST_MORE_INFO,
            note=reason,
            decided_at=datetime.utcnow().isoformat(),
        )
        _approval_chains_db.append(chain_entry)
        _save_chain_to_db(chain_entry)
        _save_proposal_to_db(proposal)

        ticket = ticket_repo.get_ticket(proposal.ticket_id)
        if ticket:
            ticket["state"] = TicketState.INVESTIGATING.value
            ticket_repo.save_ticket(proposal.ticket_id, ticket)

        log_activity(
            action="request_more_info",
            ticket_id=proposal.ticket_id,
            actor=approver_id,
            input_data={"proposal_id": proposal_id, "reason": reason},
            output_summary="Yêu cầu bổ sung thông tin và trả ticket về điều tra",
            approval_id=approval_id,
        )

        return ProposalApprovalResponse(
            proposal_id=proposal_id,
            status=proposal.status,
            approval_id=approval_id,
        )


def execute_proposal(proposal_id: str, idempotency_key: str) -> ExecuteProposalResponse:
    """Post a balanced refund journal and mark the proposal executed atomically."""
    with _approval_lock:
        if idempotency_key in _idempotency_store:
            return _idempotency_store[idempotency_key]

        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        # Đếm retry thực thi
        current_retries = _execution_failed_counts.get(proposal_id, 0)
        if current_retries >= 3 or proposal.status == ProposalStatus.EXECUTION_FAILED:
            proposal.status = ProposalStatus.EXECUTION_FAILED
            _save_proposal_to_db(proposal)
            raise HTTPException(status_code=409, detail="EXECUTION_FAILED_MAX_RETRIES_EXCEEDED")

        refund_tx_id = f"TXN-REFUND-{uuid.uuid4().hex[:8].upper()}"

        try:
            if proposal.status != ProposalStatus.APPROVED:
                raise HTTPException(status_code=409, detail="NOT_APPROVED")

            tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)
            valid_approvals = [
                c
                for c in _approval_chains_db
                if c.proposal_id == proposal_id and c.decision == ApprovalDecision.APPROVED
            ]
            if tier == "L4" and len(valid_approvals) < 2:
                raise HTTPException(status_code=409, detail="NOT_APPROVED_DUAL_REQUIRED")

            ticket = ticket_repo.get_ticket(proposal.ticket_id)
            customer_id = ticket.get("customer_id") if ticket else None
            snapshot = proposal.txn_snapshot or {}
            required_snapshot_fields = {
                "transaction_id",
                "status",
                "amount",
                "money_deducted",
                "updated_at",
            }
            if not required_snapshot_fields.issubset(snapshot):
                raise HTTPException(status_code=409, detail="TXN_SNAPSHOT_REQUIRED")
            if (
                snapshot.get("status") != "SUCCESS"
                or snapshot.get("money_deducted") is not True
                or snapshot.get("amount", 0) <= 0
            ):
                proposal.status = ProposalStatus.AWAITING_APPROVAL
                _save_proposal_to_db(proposal)
                if ticket:
                    ticket["state"] = TicketState.PENDING_APPROVAL.value
                    ticket_repo.save_ticket(proposal.ticket_id, ticket)
                raise HTTPException(status_code=409, detail="TXN_STATE_CHANGED")

            tx_id = str(snapshot["transaction_id"])
            db_session = SessionLocal()
            try:
                real_tx = db_session.scalar(select(Transaction).where(Transaction.tx_id == tx_id).with_for_update())
                if not real_tx:
                    raise HTTPException(status_code=409, detail="TXN_NOT_FOUND_AT_EXECUTION")
                if customer_id and real_tx.owner_id != customer_id:
                    raise HTTPException(status_code=403, detail="TRANSACTION_CUSTOMER_MISMATCH")
                customer = db_session.get(Customer, real_tx.owner_id)
                if customer is None or customer.kyc_status != "verified":
                    raise HTTPException(status_code=403, detail="KYC_NOT_VERIFIED")

                db_status = _enum_value(real_tx.status)
                db_updated_at = real_tx.created_at.isoformat()
                mismatch = (
                    snapshot.get("status") != db_status
                    or abs(float(snapshot.get("amount", 0)) - float(real_tx.amount)) > 0.01
                    or snapshot.get("money_deducted") != real_tx.money_deducted
                )
                if snapshot.get("updated_at"):
                    try:
                        snapshot_time = datetime.fromisoformat(str(snapshot["updated_at"]).replace("Z", "+00:00"))
                        database_time = datetime.fromisoformat(db_updated_at.replace("Z", "+00:00"))
                        if snapshot_time.tzinfo is None:
                            snapshot_time = snapshot_time.replace(tzinfo=UTC)
                        if database_time.tzinfo is None:
                            database_time = database_time.replace(tzinfo=UTC)
                        mismatch = mismatch or snapshot_time.astimezone(UTC) != database_time.astimezone(UTC)
                    except ValueError:
                        mismatch = True
                if mismatch:
                    proposal.status = ProposalStatus.AWAITING_APPROVAL
                    _save_proposal_to_db(proposal)
                    if ticket:
                        ticket["state"] = TicketState.PENDING_APPROVAL.value
                        ticket_repo.save_ticket(proposal.ticket_id, ticket)
                    raise HTTPException(status_code=409, detail="TXN_STATE_CHANGED")

                # Precondition #3 kiểm bằng sổ, không chỉ bằng `idempotency_key`:
                # khóa mất đi khi tiến trình khởi động lại, còn sổ thì không.
                if has_refund_journal(db_session, tx_id):
                    raise HTTPException(status_code=409, detail="ALREADY_REFUNDED")

                target = db_session.scalar(
                    select(Account).where(Account.customer_id == real_tx.owner_id, Account.type == AccountType.PERSONAL)
                )
                if target is None:
                    raise HTTPException(status_code=422, detail="INVALID_ACCOUNT_TYPE")
                if target.status == AccountStatus.LOCKED:
                    raise HTTPException(status_code=423, detail="ACCOUNT_LOCKED")

                amount = Decimal(str(proposal.amount))
                funding_id = "acc_suspense" if proposal.option == "rollback_ky_thuat" else real_tx.merchant_id
                funding = db_session.get(Account, funding_id) if funding_id else None
                if funding is not None and funding.status == AccountStatus.LOCKED:
                    raise HTTPException(status_code=423, detail="ACCOUNT_LOCKED")

                # Ghi sổ qua service của R2: ánh xạ `option` → nguồn tài trợ nằm
                # trong lõi đóng, và merchant thiếu tiền vẫn phải hoàn đủ cho
                # khách. Không commit ở đây — bút toán và `status = EXECUTED`
                # chốt cùng một transaction DB ngay bên dưới.
                now = datetime.now(UTC)
                try:
                    posting = post_refund(
                        db_session,
                        option=proposal.option,
                        amount=amount,
                        destination_account_id=target.account_id,
                        merchant_id=real_tx.merchant_id,
                        proposal_id=proposal_id,
                        tx_id=tx_id,
                        created_at=now,
                    )
                except InsufficientFundingError as exc:
                    raise HTTPException(status_code=422, detail="INSUFFICIENT_BALANCE_SOURCE") from exc
                if posting.merchant_shortfall:
                    logger.warning(
                        "Merchant funding shortfall for proposal %s; operator account funded refund", proposal_id
                    )

                db_session.add(
                    Transaction(
                        tx_id=refund_tx_id,
                        owner_id=real_tx.owner_id,
                        counterparty_id=None,
                        status=TransactionStatus.SUCCESS,
                        amount=amount,
                        merchant_id=real_tx.merchant_id,
                        reference_code=f"REFUND-{real_tx.tx_id}",
                        money_deducted=False,
                        created_at=now,
                    )
                )
                db_session.commit()
            except Exception:
                db_session.rollback()
                raise
            finally:
                db_session.close()

            proposal.status = ProposalStatus.EXECUTED
            _save_proposal_to_db(proposal)

            executed_time = datetime.utcnow().isoformat()

            if ticket:
                ticket["state"] = TicketState.EXECUTED.value
                ticket_repo.save_ticket(proposal.ticket_id, ticket)

            response = ExecuteProposalResponse(
                proposal_id=proposal_id,
                ticket_id=proposal.ticket_id,
                status=ProposalStatus.EXECUTED,
                refund_transaction_id=refund_tx_id,
                executed_at=executed_time,
                message="Thực thi hoàn tiền thành công",
            )

            _idempotency_store[idempotency_key] = response
            _save_idempotency_to_db(idempotency_key, response)

            log_activity(
                action="execute_refund",
                ticket_id=proposal.ticket_id,
                actor="SYSTEM",
                input_data={"proposal_id": proposal_id, "idempotency_key": idempotency_key},
                output_summary=f"Thực thi hoàn tiền qua giao dịch {refund_tx_id}",
            )

            return response

        except HTTPException as exc:
            # Tăng số lần thử lỗi nếu gặp lỗi thực thi 409
            if exc.status_code == 409 and exc.detail not in ["NOT_APPROVED", "NOT_APPROVED_DUAL_REQUIRED"]:
                _execution_failed_counts[proposal_id] = current_retries + 1
                if _execution_failed_counts[proposal_id] >= 3:
                    proposal.status = ProposalStatus.EXECUTION_FAILED
                    _save_proposal_to_db(proposal)
                    ticket = ticket_repo.get_ticket(proposal.ticket_id)
                    if ticket:
                        ticket["state"] = TicketState.INVESTIGATING.value
                        ticket_repo.save_ticket(proposal.ticket_id, ticket)
            raise exc


def get_approval_metrics() -> dict:
    """Return the M1 approval dashboard, excluding explicitly simulated cases."""
    proposals = [
        proposal for proposal in _proposals_db.values() if not (proposal.txn_snapshot or {}).get("is_simulated", False)
    ]
    proposal_by_id = {proposal.proposal_id: proposal for proposal in proposals}
    decisions = [chain for chain in _approval_chains_db if chain.proposal_id in proposal_by_id]

    def decision_summary(items: list[ApprovalChain]) -> dict:
        approved = sum(item.decision == ApprovalDecision.APPROVED for item in items)
        rejected = sum(item.decision == ApprovalDecision.REJECTED for item in items)
        durations: list[float] = []
        for item in items:
            proposal = proposal_by_id[item.proposal_id]
            try:
                durations.append(
                    (
                        datetime.fromisoformat(item.decided_at) - datetime.fromisoformat(proposal.created_at)
                    ).total_seconds()
                )
            except (TypeError, ValueError):
                continue
        return {
            "approved": approved,
            "rejected": rejected,
            "average_decision_seconds": round(sum(durations) / len(durations), 2) if durations else 0,
            "reappeal_rate": 0,
        }

    by_staff: dict[str, list[ApprovalChain]] = {}
    by_tier: dict[str, list[ApprovalChain]] = {}
    for item in decisions:
        by_staff.setdefault(item.approver_id, []).append(item)
        by_tier.setdefault(_enum_value(item.tier), []).append(item)

    by_version: dict[str, list[RefundProposal]] = {}
    for proposal in proposals:
        by_version.setdefault(proposal.param_version_id or "unversioned", []).append(proposal)

    return {
        "by_staff": {staff: decision_summary(items) for staff, items in sorted(by_staff.items())},
        "by_tier": {
            tier: {
                **decision_summary(items),
                "sla_breaches": sum(
                    p.recommended_tier == tier and p.proposal_id in _sla_breached_set for p in proposals
                ),
            }
            for tier, items in sorted(by_tier.items())
        },
        "by_workflow_version": {
            version: {
                "proposals_created": len(items),
                "executed_refund_total": sum(p.amount for p in items if p.status == ProposalStatus.EXECUTED),
                "rejection_rate": round(sum(p.status == ProposalStatus.REJECTED for p in items) / len(items), 4)
                if items
                else 0,
                "reappeal_rate": 0,
            }
            for version, items in sorted(by_version.items())
        },
    }


def _queue_item(prop: RefundProposal, rec_tier: str, can_approve: bool) -> ProposalQueueItem:
    """Dựng một dòng hàng chờ kèm ngữ cảnh ticket để UI không phải bịa dữ liệu."""
    ticket = ticket_repo.get_ticket(prop.ticket_id) or {}
    return ProposalQueueItem(
        proposal_id=prop.proposal_id,
        ticket_id=prop.ticket_id,
        amount=prop.amount,
        risk_score=prop.risk_score,
        recommended_tier=rec_tier,
        status=prop.status,
        can_approve=can_approve,
        sla_deadline=prop.sla_deadline,
        created_at=prop.created_at,
        customer_id=ticket.get("customer_id") or ticket.get("authenticated_user_id"),
        category=ticket.get("category"),
        classification=ticket.get("classification"),
        ticket_state=ticket.get("state"),
        option=prop.option,
        fraud_flag=prop.fraud_flag,
    )


def get_approval_queue(
    tier: str,
    approver_role: str | None = None,
) -> ApprovalQueueResponse:
    """Lấy danh sách đề xuất trong hàng chờ phê duyệt theo tier."""
    tier_upper = tier.upper()

    pending_proposals: list[ProposalQueueItem] = []
    for prop in _proposals_db.values():
        rec_tier = prop.recommended_tier or route_tier(prop.amount, prop.risk_score)
        if rec_tier == tier_upper and prop.status in [
            ProposalStatus.AWAITING_APPROVAL,
            ProposalStatus.AWAITING_SECOND_APPROVAL,
        ]:
            can_appr = can_view_queue_tier(approver_role, tier_upper) if approver_role else True
            pending_proposals.append(_queue_item(prop, rec_tier, can_appr))

    return ApprovalQueueResponse(proposals=pending_proposals)


def get_manual_review_queue() -> ApprovalQueueResponse:
    """Lấy danh sách hàng chờ xem xét thủ công (S8).

    Bao gồm proposal thực thi thất bại và các ticket bị escalate (SLA, gian lận,
    hoặc chờ người xem xét) theo ánh xạ trạng thái ↔ màn hình của S8.
    """
    review_items: list[ProposalQueueItem] = []
    for prop in _proposals_db.values():
        if prop.status == ProposalStatus.EXECUTION_FAILED:
            review_items.append(_queue_item(prop, prop.recommended_tier or "L4", True))
    return ApprovalQueueResponse(proposals=review_items)


def build_case_detail(proposal_id: str) -> dict:
    """Gom hồ sơ quyết định đầy đủ cho màn S6: đề xuất, ticket, chính sách, lịch sử."""
    proposal = _proposals_db.get(proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

    ticket = ticket_repo.get_ticket(proposal.ticket_id) or {}
    chain = [item for item in _approval_chains_db if item.proposal_id == proposal_id]

    citation_internal = None
    citation_customer = None
    clause_code = proposal.clause_code or ticket.get("clause_code")
    if clause_code:
        from src.services.policy_service import resolve_policy

        try:
            snapshot = proposal.txn_snapshot or {}
            policy = resolve_policy(
                clause_code=clause_code,
                transaction_created_at=str(snapshot.get("updated_at") or proposal.created_at),
            )
            citation_internal = policy.citation_internal
            citation_customer = policy.citation_customer
        except (HTTPException, ValueError) as exc:
            logger.warning("Không tra được chính sách %s cho case %s: %s", clause_code, proposal_id, exc)

    with engine.connect() as connection:
        rows = connection.execute(
            select(routing_events_table)
            .where(routing_events_table.c.proposal_id == proposal_id)
            .order_by(routing_events_table.c.id)
        ).mappings()
        routing_history = [{**row, "reasons": json.loads(row["reasons"])} for row in rows]

    return {
        "proposal": proposal,
        "routing_history": routing_history,
        "ticket": {
            "ticket_id": proposal.ticket_id,
            "customer_id": ticket.get("customer_id") or ticket.get("authenticated_user_id"),
            "category": ticket.get("category"),
            "reason_code": ticket.get("reason_code"),
            "classification": ticket.get("classification"),
            "state": ticket.get("state"),
            "note": ticket.get("note") or (ticket.get("form_data") or {}).get("note"),
            "evidence": ticket.get("evidence") or [],
            "created_at": ticket.get("created_at"),
        },
        "policy": {
            "clause_code": clause_code,
            "citation_internal": citation_internal,
            "citation_customer": citation_customer,
        },
        "risk_factors": _risk_factors(proposal, ticket),
        "approval_chain": chain,
        "timeline": [log.model_dump() for log in get_activity_logs(proposal.ticket_id)],
    }


def _risk_factors(proposal: RefundProposal, ticket: dict) -> list[dict[str, str]]:
    """Liệt kê phản chứng có thật để người duyệt đọc trước khi bấm nút.

    Mỗi mục dựng từ dữ liệu hệ thống — không có mục nào được viết cứng trong UI.
    """
    factors: list[dict[str, str]] = []
    snapshot = proposal.txn_snapshot or {}

    if proposal.fraud_flag and proposal.fraud_flag != "none":
        factors.append(
            {
                "level": "high",
                "label": "Tín hiệu gian lận",
                "detail": f"Hệ điều tra gắn cờ nghi vấn `{proposal.fraud_flag}` cho giao dịch này.",
            }
        )
    if proposal.risk_score == RiskScore.HIGH:
        factors.append(
            {
                "level": "high",
                "label": "Điểm rủi ro cao",
                "detail": "Hồ sơ được chấm rủi ro cao; cần đối chiếu thêm trước khi duyệt.",
            }
        )
    if not snapshot.get("money_deducted", True):
        factors.append(
            {
                "level": "high",
                "label": "Chưa xác nhận trừ tiền",
                "detail": "Bản ghi giao dịch không xác nhận tiền đã bị trừ.",
            }
        )
    if proposal.superseded_proposal_id:
        factors.append(
            {
                "level": "medium",
                "label": "Hồ sơ khiếu nại lại",
                "detail": f"Thay thế đề xuất {proposal.superseded_proposal_id} đã bị từ chối ở cấp "
                f"{proposal.rejected_at_tier or 'trước'}.",
            }
        )

    customer_id = ticket.get("customer_id") or ticket.get("authenticated_user_id")
    if customer_id:
        velocity = count_velocity_30d(str(customer_id))
        if velocity > 1:
            factors.append(
                {
                    "level": "medium",
                    "label": "Tần suất khiếu nại",
                    "detail": f"Khách hàng có {velocity} đề xuất hoàn tiền trong 30 ngày gần nhất.",
                }
            )

    if not factors:
        factors.append(
            {
                "level": "low",
                "label": "Không phát hiện phản chứng tự động",
                "detail": "Các kiểm tra rủi ro tự động đều đạt. Người duyệt vẫn chịu trách nhiệm xác nhận cuối cùng.",
            }
        )
    return factors


def scan_and_escalate_slas() -> int:
    """Hàm quét tất cả proposal trong hệ thống và tự động escalate các proposal quá sla_deadline."""
    now_str = datetime.utcnow().isoformat()
    escalated_count = 0

    for prop in list(_proposals_db.values()):
        if prop.status in [ProposalStatus.AWAITING_APPROVAL, ProposalStatus.AWAITING_SECOND_APPROVAL]:
            if prop.sla_deadline and prop.sla_deadline < now_str:
                escalate_proposal_sla(prop.proposal_id)
                escalated_count += 1

    return escalated_count


def escalate_proposal_sla(proposal_id: str) -> None:
    """Xử lý quá hạn SLA: Tự động chuyển recommended_tier lên 1 cấp và ghi log activity."""
    with _approval_lock:
        proposal = get_proposal(proposal_id)
        if not proposal:
            raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

        current_tier = proposal.recommended_tier or route_tier(proposal.amount, proposal.risk_score)

        if current_tier == "L4":
            if proposal_id not in _sla_breached_set:
                _sla_breached_set.add(proposal_id)
                log_activity(
                    action="sla_breach",
                    ticket_id=proposal.ticket_id,
                    actor="SYSTEM",
                    input_data={"proposal_id": proposal_id, "old_tier": "L4", "new_tier": "L4"},
                    output_summary="SLA breached at L4 - High priority management alert",
                )
            return

        next_tier_map = {"L1": "L2", "L2": "L3", "L3": "L4"}
        new_tier = next_tier_map.get(current_tier, "L4")

        proposal.recommended_tier = new_tier
        n_days, n_hours = get_sla_duration_for_tier(new_tier)
        proposal.sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)

        _sla_breached_set.add(proposal_id)
        _save_proposal_to_db(
            proposal,
            {
                "kind": "sla",
                "reasons": json.dumps([f"Quá hạn xử lý ở {current_tier}, chuyển hồ sơ lên {new_tier}."]),
            },
        )

        log_activity(
            action="sla_breach",
            ticket_id=proposal.ticket_id,
            actor="SYSTEM",
            input_data={"proposal_id": proposal_id, "old_tier": current_tier, "new_tier": new_tier},
            output_summary=f"Quá hạn SLA, nâng cấp duyệt từ {current_tier} lên {new_tier}",
        )

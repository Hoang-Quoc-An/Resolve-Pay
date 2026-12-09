"""Tool propose_resolution — Đề xuất phương án hoàn tiền (NV3)."""

import uuid
from datetime import datetime

from fastapi import HTTPException
from langchain.tools import tool

from src.agents.state import ProposalStatus, RiskScore
from src.models.schemas import RefundProposal
from src.models.transaction import TransactionStatus
from src.services.approval_service import count_velocity_30d, get_sla_duration_for_tier, register_proposal, route_tier
from src.services.business_days import add_business_days
from src.services.db import SessionLocal
from src.services.state_machine import ticket_repo
from src.services.transaction_repository import TransactionRepository


@tool
def propose_resolution(
    ticket_id: str,
    amount: float,
    option: str,
    risk_score: str,
    fraud_flag: str,
    clause_code: str,
    evidence: list[str] | None = None,
    transaction_id: str | None = None,
) -> dict:
    """Đề xuất phương án xử lý hoàn tiền cho ticket khiếu nại.

    Yêu cầu bắt buộc phải nhận giao dịch thật từ DB qua transaction_id hoặc ticket tx_id.
    Không tự tạo snapshot giả định thành công.
    """
    if not risk_score or str(risk_score).strip() == "":
        raise HTTPException(status_code=400, detail="MISSING_RISK_SIGNAL")

    if not clause_code or str(clause_code).strip() == "":
        raise HTTPException(status_code=400, detail="MISSING_CLAUSE")

    proposal_id = f"RP-{uuid.uuid4().hex[:6].upper()}"
    evidence_list = evidence or []

    # Truy vấn ticket & customer_id để đếm velocity 30 ngày
    ticket = ticket_repo.get_ticket(ticket_id)
    cid = ticket.get("customer_id", "") if ticket else ""
    target_tx_id = transaction_id or (ticket.get("tx_id") if ticket else None)

    velocity_count = count_velocity_30d(cid) if cid else 0

    # Truy vấn giao dịch thật từ TransactionRepository
    real_tx = None
    if target_tx_id:
        try:
            db_session = SessionLocal()
            try:
                repo = TransactionRepository(db_session)
                real_tx = repo.get_transaction_by_tx_id(target_tx_id)
            finally:
                db_session.close()
        except Exception:
            pass

    # Nếu không tìm thấy giao dịch thật -> Ném lỗi không có giao dịch (Không tạo snapshot giả)
    if not real_tx:
        raise HTTPException(status_code=404, detail="TRANSACTION_NOT_FOUND")

    # Giao dịch không ở trạng thái SUCCESS hoặc chưa bị trừ tiền -> Không đủ điều kiện hoàn tiền
    tx_status_str = real_tx.status.value if hasattr(real_tx.status, "value") else str(real_tx.status)
    if tx_status_str != TransactionStatus.SUCCESS.value or not real_tx.money_deducted:
        raise HTTPException(status_code=422, detail="TRANSACTION_NOT_ELIGIBLE_FOR_REFUND")

    txn_snapshot = {
        "transaction_id": real_tx.tx_id,
        "status": tx_status_str,
        "amount": float(real_tx.amount),
        "money_deducted": real_tx.money_deducted,
        "updated_at": real_tx.created_at.isoformat()
        if hasattr(real_tx.created_at, "isoformat")
        else str(real_tx.created_at),
    }

    # Định tuyến cấp phê duyệt với velocity thật
    recommended_tier = route_tier(
        amount=amount,
        risk_score=risk_score,
        velocity_count=velocity_count,
        fraud_flag=fraud_flag,
    )

    # Tính SLA chuẩn theo cấp: L1 (2h), L2 (4h), L3 (1d), L4 (2d)
    n_days, n_hours = get_sla_duration_for_tier(recommended_tier)
    sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)

    proposal = RefundProposal(
        proposal_id=proposal_id,
        ticket_id=ticket_id,
        amount=amount,
        option=option,
        risk_score=RiskScore(risk_score.lower()) if risk_score.lower() in ["low", "medium", "high"] else RiskScore.LOW,
        fraud_flag=fraud_flag,
        clause_code=clause_code,
        txn_snapshot=txn_snapshot,
        recommended_tier=recommended_tier,
        sla_deadline=sla_deadline,
        status=ProposalStatus.DRAFT,
        evidence=evidence_list,
        created_by="AI_AGENT",
        created_at=datetime.utcnow().isoformat(),
    )

    register_proposal(proposal)

    return {
        "status": "success",
        "proposal_id": proposal_id,
        "recommended_tier": recommended_tier,
        "proposal": proposal.model_dump(),
    }

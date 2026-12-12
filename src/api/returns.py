"""Authenticated inbox for the receiving wallet."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.auth import DEMO_OTP
from src.api.transactions import get_authenticated_user_id
from src.models.return_request import ReturnRequest
from src.models.ticket import Ticket
from src.models.transaction import Transaction
from src.services.auth_service import AuthService
from src.services.db import get_db
from src.services.return_service import respond, utc

router = APIRouter(prefix="/wallet/returns", tags=["Wallet"])


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "reject"]
    otp: str | None = None


@router.get("")
def inbox(user: str = Depends(get_authenticated_user_id), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(ReturnRequest, Ticket, Transaction)
        .join(Ticket, Ticket.ticket_id == ReturnRequest.ticket_id)
        .join(Transaction, Transaction.tx_id == ReturnRequest.tx_id)
        .where(
            ReturnRequest.recipient_id == user, Transaction.counterparty_id == user, Ticket.state != "ESCALATED_FRAUD"
        )
        .order_by(Ticket.created_at.desc())
    )
    return [
        dict(
            ticket_id=req.ticket_id,
            tx_id=req.tx_id,
            amount=int(req.amount),
            transferred_at=utc(tx.created_at),
            state=ticket.state,
            deadline=utc(ticket.sla_deadline) if ticket.sla_deadline else None,
            reminded=bool(req.reminded_at),
        )
        for req, ticket, tx in rows
    ]


@router.post("/{ticket_id}")
def decide(
    ticket_id: str, decision: Decision, user: str = Depends(get_authenticated_user_id), db: Session = Depends(get_db)
) -> dict[str, str]:
    req = db.scalar(
        select(ReturnRequest).where(ReturnRequest.ticket_id == ticket_id, ReturnRequest.recipient_id == user)
    )
    if req is None:
        raise HTTPException(404, "Không tìm thấy yêu cầu.")
    accept = decision.action == "accept"
    if accept:
        key = "return:" + user
        if AuthService.is_locked(key):
            raise HTTPException(429, "TOO_MANY_ATTEMPTS")
        if decision.otp != DEMO_OTP:
            AuthService.record_otp_attempt(key)
            raise HTTPException(403, "INVALID_OTP")
        AuthService.clear_attempts(key)
    state = respond(db, ticket_id, user, accept)
    if not state:
        raise HTTPException(409, "Yêu cầu đã được xử lý. Vui lòng tải lại ví.")
    return {"state": state}

"""POL-0005. Only the authenticated recipient can authorize a ledger posting."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.agents.state import TicketState as State
from src.agents.tools.check_fraud_signal import _evaluate_fraud_signal
from src.models.ledger import LedgerDirection, LedgerEntry
from src.models.return_request import ReturnRequest
from src.models.ticket import Ticket
from src.models.transaction import Account, AccountStatus, AccountType, Transaction, TransactionStatus
from src.services.db import SessionLocal
from src.services.ledger_service import has_refund_journal, post_transfer
from src.services.logging_service import log_activity
from src.services.partner_bank_service import partner_bank_service
from src.services.state_machine import ticket_repo, transition_state

RESPONSE_WINDOW = timedelta(hours=72)
REMIND_AFTER = timedelta(hours=24)


def utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _event(db: Session, ticket: Ticket, action: str, actor: str = "SYSTEM", detail: str = "") -> None:
    log_activity(
        action="return." + action,
        ticket_id=ticket.ticket_id,
        actor=actor,
        output_summary=detail or ticket.state,
        db_session=db,
    )


def _move(ticket: Ticket, target: State) -> None:
    ticket.state = transition_state({"state": ticket.state}, target)["state"]
    ticket.updated_at = datetime.now(UTC)
    ticket.sla_deadline = None


def _review(db: Session, ticket: Ticket, req: ReturnRequest, reason: str) -> None:
    req.reason = reason
    _move(ticket, State.RETURN_FAILED)
    _event(db, ticket, "review", detail=reason)


def _matches_original(db: Session, tx: Transaction, sender: Account, recipient: Account) -> bool:
    """Require an unambiguous, balanced original journal before debiting either wallet."""
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.tx_id == tx.tx_id)).all()
    return (
        len(entries) == 2
        and entries[0].journal_id == entries[1].journal_id
        and {(entry.direction, entry.account_id, entry.amount) for entry in entries}
        == {
            (LedgerDirection.DEBIT, sender.account_id, tx.amount),
            (LedgerDirection.CREDIT, recipient.account_id, tx.amount),
        }
    )


def _problem(db: Session, tx: Transaction, ticket: Ticket, req: ReturnRequest) -> str | None:
    if (
        ticket.category != "chuyen_nham"
        or ticket.customer_id != tx.owner_id
        or tx.merchant_id
        or tx.status != TransactionStatus.SUCCESS
        or not tx.money_deducted
        or tx.amount <= 0
        or tx.amount != req.amount
        or tx.counterparty_id != req.recipient_id
        or tx.counterparty_id == tx.owner_id
    ):
        return "INVALID_TRANSFER"
    if has_refund_journal(db, tx.tx_id):
        return "ALREADY_REFUNDED"
    # An unlinked payment is a reason for review, never proof of repayment.
    if tx.counterparty_id and db.scalar(
        select(Transaction.tx_id)
        .where(
            Transaction.owner_id == tx.counterparty_id,
            Transaction.counterparty_id == tx.owner_id,
            Transaction.amount == tx.amount,
            Transaction.status == TransactionStatus.SUCCESS,
            Transaction.money_deducted.is_(True),
            Transaction.created_at > tx.created_at,
        )
        .limit(1)
    ):
        return "POSSIBLE_PRIOR_RETURN"
    return None


def open_return(result: dict[str, Any]) -> dict[str, Any]:
    """Persist the inbox entry and the agent outcome together, outside dry runs."""
    ticket_id = result["ticket_id"]
    with SessionLocal.begin() as db:
        ticket = db.get(Ticket, ticket_id, with_for_update=True)
        if not ticket:
            raise ValueError("Missing persistent ticket")
        tx = db.get(Transaction, ticket.tx_id, with_for_update=True)
        existing = db.get(ReturnRequest, ticket.tx_id)
        if existing and existing.ticket_id == ticket_id:
            db.rollback()
            return ticket_repo.refresh_return(ticket_id)
        ticket.classification = result["classification"]
        ticket.clause_code = result["clause_code"]
        ticket.state = State.AWAITING_RECIPIENT.value
        ticket.updated_at = datetime.now(UTC)
        if existing:
            _move(ticket, State.RETURN_FAILED)
            _event(db, ticket, "review", detail="DUPLICATE_REQUEST")
        elif tx is None or tx.merchant_id or ticket.category != "chuyen_nham":
            _move(ticket, State.RETURN_FAILED)
            _event(db, ticket, "review", detail="INVALID_TRANSFER")
        else:
            req = ReturnRequest(tx_id=tx.tx_id, ticket_id=ticket_id, recipient_id=tx.counterparty_id, amount=tx.amount)
            db.add(req)
            issue = _problem(db, tx, ticket, req)
            if (
                _evaluate_fraud_signal(tx)["fraud_flag"] != "none"
                or ticket.reason_code == "suspected_scam"
                or (result.get("fraud_info") or {}).get("fraud_flag") != "none"
            ):
                _move(ticket, State.ESCALATED_FRAUD)
                _event(db, ticket, "fraud")
            elif issue:
                _review(db, ticket, req, issue)
            elif not tx.counterparty_id:
                if tx.partner_reference:
                    req.partner_reference = partner_bank_service.request_return(tx.tx_id)
                    _move(ticket, State.RETURN_PARTNER)
                    _event(db, ticket, "partner", detail=req.partner_reference)
                else:
                    _review(db, ticket, req, "UNKNOWN_RECIPIENT")
            else:
                ticket.sla_deadline = ticket.updated_at + RESPONSE_WINDOW
                _event(db, ticket, "sent")
    return ticket_repo.refresh_return(ticket_id)


def _expire(db: Session, ticket: Ticket) -> None:
    _move(ticket, State.RECIPIENT_TIMEOUT)
    _event(db, ticket, "timeout")


def scan_returns(now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    changed = []
    with SessionLocal.begin() as db:
        due = (
            select(Ticket, ReturnRequest)
            .join(ReturnRequest, ReturnRequest.ticket_id == Ticket.ticket_id)
            .where(
                Ticket.state == State.AWAITING_RECIPIENT,
                (Ticket.sla_deadline <= now)
                | (
                    (ReturnRequest.reminded_at.is_(None))
                    & (Ticket.sla_deadline <= now + RESPONSE_WINDOW - REMIND_AFTER)
                ),
            )
            .with_for_update(skip_locked=True)
        )
        for ticket, req in db.execute(due):
            if utc(ticket.sla_deadline) <= now:
                if _claim(db, ticket.ticket_id):
                    _expire(db, ticket)
                    changed.append(ticket.ticket_id)
            elif db.execute(
                update(ReturnRequest)
                .where(
                    ReturnRequest.tx_id == req.tx_id,
                    ReturnRequest.reminded_at.is_(None),
                    ReturnRequest.responded_at.is_(None),
                )
                .values(reminded_at=now)
            ).rowcount:
                _event(db, ticket, "reminder")
    for ticket_id in changed:
        ticket_repo.refresh_return(ticket_id)


def _claim(db: Session, ticket_id: str) -> bool:
    # Conditional write also serializes SQLite, which ignores SELECT FOR UPDATE.
    return bool(
        db.execute(
            update(Ticket)
            .where(Ticket.ticket_id == ticket_id, Ticket.state == State.AWAITING_RECIPIENT)
            .values(updated_at=datetime.now(UTC))
        ).rowcount
    )


def respond(db: Session, ticket_id: str, recipient: str, accept: bool) -> str | None:
    """Caller has authenticated the recipient and verified OTP for consent."""
    if not _claim(db, ticket_id):
        return None
    ticket = db.get(Ticket, ticket_id, populate_existing=True)
    tx = db.get(Transaction, ticket.tx_id, with_for_update=True, populate_existing=True)
    req = db.get(ReturnRequest, ticket.tx_id, populate_existing=True)
    if not req or req.ticket_id != ticket_id or req.recipient_id != recipient:
        db.rollback()
        return None
    now = datetime.now(UTC)
    if not ticket.sla_deadline or utc(ticket.sla_deadline) <= now:
        _expire(db, ticket)
    elif not accept:
        req.responded_at = now
        _move(ticket, State.RECIPIENT_REJECTED)
        _event(db, ticket, "rejected", recipient)
    else:
        req.responded_at = now
        _move(ticket, State.RECIPIENT_ACCEPTED)
        _event(db, ticket, "accepted", recipient)
        _move(ticket, State.RETURN_PROCESSING)
        _event(db, ticket, "processing")
        accounts = {
            a.customer_id: a
            for a in db.scalars(
                select(Account)
                .where(Account.type == AccountType.PERSONAL, Account.customer_id.in_([recipient, ticket.customer_id]))
                .order_by(Account.account_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        }
        source, dest = accounts.get(recipient), accounts.get(ticket.customer_id)
        issue = _problem(db, tx, ticket, req)
        if _evaluate_fraud_signal(tx)["fraud_flag"] != "none":
            _move(ticket, State.ESCALATED_FRAUD)
            _event(db, ticket, "fraud")
        elif issue:
            _review(db, ticket, req, issue)
        elif not source or not dest or source.status != AccountStatus.ACTIVE or dest.status != AccountStatus.ACTIVE:
            _review(db, ticket, req, "ACCOUNT_UNAVAILABLE")
        elif not _matches_original(db, tx, dest, source):
            _review(db, ticket, req, "ORIGINAL_JOURNAL_MISMATCH")
        elif source.balance < req.amount:
            _review(db, ticket, req, "INSUFFICIENT_BALANCE")
        else:
            req.journal_id = post_transfer(
                db, from_account_id=source.account_id, to_account_id=dest.account_id, amount=req.amount, tx_id=tx.tx_id
            )
            _move(ticket, State.RETURN_COMPLETED)
            _event(db, ticket, "completed", detail=req.journal_id)
    state = ticket.state
    db.commit()
    ticket_repo.refresh_return(ticket_id)
    return state

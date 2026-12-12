from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.api.auth import DEMO_OTP
from src.models.return_request import ReturnRequest
from src.models.ticket import Ticket
from src.models.transaction import Account, AccountStatus, Transaction
from src.services.auth_service import AuthService
from src.services.db import SessionLocal
from src.services.ledger_service import has_refund_journal, ledger_balance
from src.services.return_service import scan_returns
from src.services.state_machine import ticket_repo

pytestmark = pytest.mark.asyncio
API = "/api/v1"
INBOX = API + "/wallet/returns"


def headers(user="cus_882"):
    return {"Authorization": "Bearer " + AuthService.issue_session(user)}


def balances():
    with SessionLocal() as db:
        return tuple(db.get(Account, a).balance for a in ("acc_882", "acc_777"))


async def transfer(client, reverse=False, amount=23000):
    response = await client.post(
        API + "/transfers",
        headers=headers("cus_777" if reverse else "cus_882"),
        json={"recipient": "0901234567" if reverse else "0907654321", "amount": amount, "idempotency_key": uuid4().hex},
    )
    assert response.status_code == 201, response.text
    return response.json()["tx_id"]


async def claim(client, tx, reason="wrong_person"):
    body = {"category": "chuyen_nham", "reason_code": reason, "tx_id": tx}
    response = await client.post(API + "/complaints", headers=headers(), json=body)
    assert response.status_code == 200, response.text
    ticket = response.json()["ticket_id"]
    if response.json()["state"] == "NEW":
        dispatched = await client.post(API + "/tickets", json={"ticket_id": ticket})
        assert dispatched.status_code == 200, dispatched.text
    return ticket


async def test_return_end_to_end(client):
    before = balances()
    tx = await transfer(client)
    ticket = await claim(client, tx)
    assert ticket == await claim(client, tx)
    path = INBOX + "/" + ticket
    recipient = headers("cus_777")
    rows = (await client.get(INBOX, headers=recipient)).json()
    row = next(r for r in rows if r["ticket_id"] == ticket)
    assert row["state"] == "AWAITING_RECIPIENT" and row["amount"] == 23000
    assert "customer_id" not in row and "phone" not in row
    assert (await client.get(INBOX)).status_code == 401
    assert (
        await client.post(API + "/auth/verify", json={"phone_number": "0900000000", "otp": DEMO_OTP})
    ).status_code == 401
    payload = {"action": "accept", "otp": DEMO_OTP}
    for user in ("cus_882", "cus_910"):
        assert (await client.post(path, headers=headers(user), json=payload)).status_code == 404
    assert (await client.post(path, headers=recipient, json={**payload, "amount": 1})).status_code == 422
    assert (await client.post(path, headers=recipient, json={"action": "accept", "otp": "000000"})).status_code == 403
    assert balances() == (before[0] - 23000, before[1] + 23000)
    assert (await client.post(path, headers=recipient, json=payload)).json()["state"] == "RETURN_COMPLETED"
    assert (await client.post(path, headers=recipient, json=payload)).status_code == 409
    assert balances() == before
    ticket_repo.clear()
    progress = (await client.get(API + "/tickets/" + ticket, headers=headers())).json()
    assert progress["state"] == "RETURN_COMPLETED" and not progress["proposal_id"]
    assert "return.completed" in [e["action"] for e in progress["timeline"]]
    with SessionLocal() as db:
        assert has_refund_journal(db, tx)
        assert tuple(ledger_balance(db, a) for a in ("acc_882", "acc_777")) == before


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("refusal", "RECIPIENT_REJECTED"),
        ("timeout", "RECIPIENT_TIMEOUT"),
        ("locked", "RETURN_FAILED"),
        ("insufficient", "RETURN_FAILED"),
        ("paid", "RETURN_FAILED"),
        ("fraud", "ESCALATED_FRAUD"),
        ("partner", "RETURN_PARTNER"),
    ],
)
async def test_no_debit(client, case, expected, monkeypatch):
    if case == "partner":
        from src.config import get_settings

        monkeypatch.setattr(get_settings(), "enable_fault_injection", True)
        result = await client.post(
            API + "/transfers",
            headers=headers(),
            json={
                "recipient": "linked_wallet",
                "amount": 23000,
                "scenario": "partner_success",
                "idempotency_key": uuid4().hex,
            },
        )
        tx = result.json()["tx_id"]
    else:
        tx = await transfer(client)
    ticket = await claim(client, tx, "suspected_scam" if case == "fraud" else "wrong_person")
    if case == "paid":
        await transfer(client, reverse=True)
    if case == "timeout":
        now = datetime.now(UTC)
        scan_returns(now + timedelta(hours=25))
        scan_returns(now + timedelta(hours=26))
        with SessionLocal() as db:
            assert db.get(ReturnRequest, tx).reminded_at is not None
        scan_returns(now + timedelta(hours=73))
    with SessionLocal.begin() as db:
        account = db.get(Account, "acc_777")
        balance = account.balance
        if case == "locked":
            account.status = AccountStatus.LOCKED
        if case == "insufficient":
            account.balance = 0
    try:
        before = balances()
        response = await client.post(
            INBOX + "/" + ticket,
            headers=headers("cus_777"),
            json={"action": "reject" if case == "refusal" else "accept", "otp": DEMO_OTP},
        )
        assert response.status_code == (404 if case in ("partner", "fraud") else 409 if case == "timeout" else 200)
        assert balances() == before
        with SessionLocal() as db:
            assert db.get(Ticket, ticket).state == expected
            assert not has_refund_journal(db, tx)
            if case == "partner":
                assert db.get(ReturnRequest, tx).partner_reference
    finally:
        with SessionLocal.begin() as db:
            account = db.get(Account, "acc_777")
            account.status = AccountStatus.ACTIVE
            account.balance = balance


async def test_simultaneous_consent_posts_once(client):
    import asyncio

    before = balances()
    ticket = await claim(client, await transfer(client, amount=31001))
    path = INBOX + "/" + ticket

    async def confirm():
        return await client.post(path, headers=headers("cus_777"), json={"action": "accept", "otp": DEMO_OTP})

    replies = await asyncio.gather(confirm(), confirm())
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert balances() == before


async def test_late_consent_without_scanner_and_staff_closure(client):
    from src.models.approval import Approver, ApproverRole
    from src.services.approval_service import add_approver
    from src.services.auth_service import StaffAuthService

    ticket = await claim(client, await transfer(client, amount=31002))
    with SessionLocal.begin() as db:
        db.get(Ticket, ticket).sla_deadline = datetime.now(UTC) - timedelta(seconds=10)
    before = balances()
    response = await client.post(
        INBOX + "/" + ticket, headers=headers("cus_777"), json={"action": "accept", "otp": DEMO_OTP}
    )
    assert response.json()["state"] == "RECIPIENT_TIMEOUT"
    add_approver(Approver(approver_id="return_l4", full_name="Return reviewer", role=ApproverRole.STAFF_L4))
    token, _ = StaffAuthService.issue_session("return_l4", "staff_l4")
    staff = {"Authorization": "Bearer " + token}
    path = API + "/staff/complaints/" + ticket + "/review"
    assert (
        await client.post(path, headers=staff, json={"action": "retry_execution", "note": "Không được phép"})
    ).status_code == 409
    closed = await client.post(path, headers=staff, json={"action": "close", "note": "Đã hướng dẫn người gửi"})
    assert closed.json()["state"] == "CLOSED"
    assert balances() == before


async def test_no_debit_without_matching_original_journal(client):
    tx = await transfer(client, amount=31003)
    with SessionLocal.begin() as db:
        db.get(Transaction, tx).amount = 31004
    ticket = await claim(client, tx)
    before = balances()
    result = await client.post(
        INBOX + "/" + ticket, headers=headers("cus_777"), json={"action": "accept", "otp": DEMO_OTP}
    )
    assert result.json()["state"] == "RETURN_FAILED"
    with SessionLocal() as db:
        assert db.get(ReturnRequest, tx).reason == "ORIGINAL_JOURNAL_MISMATCH"
    assert balances() == before

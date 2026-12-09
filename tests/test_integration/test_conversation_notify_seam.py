"""Seam S-12 chạy qua đường thật: khách duyệt xong thì thông báo về đúng đoạn chat.

Đây là hai kịch bản nghiệm thu của v3 nhìn từ phía dữ liệu — kịch bản Playwright
tương ứng thuộc R1. Test này bám vào chỗ ticket đổi trạng thái thật (`approve_proposal`,
`execute_proposal`, `reject_proposal`) chứ không gọi thẳng hook, vì thứ dễ hỏng
không phải bản thân hook mà là một nhánh đổi state nào đó không đi qua nó.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from src.agents.state import FraudFlag, ProposalStatus, RiskScore, TicketState
from src.models.approval import Approver, ApproverRole
from src.models.conversation import ConversationPhase, MessageRole
from src.models.schemas import RefundProposal
from src.models.transaction import Transaction, TransactionStatus
from src.services import conversation_service as svc
from src.services.approval_service import (
    add_approver,
    approve_proposal,
    clear_approval_store,
    execute_proposal,
    register_proposal,
)
from src.services.db import SessionLocal
from src.services.state_machine import ticket_repo

CUSTOMER = "cus_882"


@pytest.fixture(autouse=True)
def approval_store():
    clear_approval_store()
    add_approver(Approver(approver_id="nv_101", full_name="Nguyen Van L1", role=ApproverRole.STAFF_L1))
    yield
    clear_approval_store()


def _open_thread_for(ticket_id: str) -> str:
    with SessionLocal.begin() as session:
        conversation = svc.create_conversation(session, customer_id=CUSTOMER)
        svc.append_message(
            session,
            conversation.conversation_id,
            role=MessageRole.CUSTOMER,
            body="Giao dịch báo lỗi nhưng tiền vẫn bị trừ",
        )
        svc.attach_ticket(session, conversation.conversation_id, ticket_id)
        return conversation.conversation_id


def _fresh_transaction() -> tuple[str, datetime]:
    """Giao dịch riêng cho từng lần chạy.

    `data/pytest.db` dùng chung giữa các lần chạy và sổ cái không xóa được, nên
    một mã giao dịch cố định sẽ chạm precheck `ALREADY_REFUNDED` ở lần thứ hai.
    """
    tx_id = f"GD-SEAM-{uuid4().hex[:8].upper()}"
    created_at = datetime.now(UTC).replace(microsecond=0)
    with SessionLocal.begin() as session:
        session.add(
            Transaction(
                tx_id=tx_id,
                owner_id=CUSTOMER,
                counterparty_id=None,
                # Có merchant thật để khoản hoàn lấy nguồn từ merchant. Giao dịch
                # không merchant rơi vào nhánh ứng trước của `acc_operator`, một
                # đường dài hơn và không liên quan gì tới seam đang kiểm.
                merchant_id="m_772",
                status=TransactionStatus.SUCCESS,
                amount=Decimal("150000"),
                money_deducted=True,
                created_at=created_at,
            )
        )
    return tx_id, created_at


def _proposal(proposal_id: str, ticket_id: str) -> RefundProposal:
    tx_id, created_at = _fresh_transaction()
    return RefundProposal(
        proposal_id=proposal_id,
        ticket_id=ticket_id,
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        fraud_flag=FraudFlag.NONE,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
        txn_snapshot={
            "transaction_id": tx_id,
            "status": "SUCCESS",
            "amount": 150000,
            "money_deducted": True,
            "updated_at": created_at.isoformat(),
        },
    )


def _snapshot(conversation_id: str) -> tuple[ConversationPhase, list[str | None]]:
    with SessionLocal() as session:
        conversation = svc.get_conversation(session, conversation_id)
        states = [message.ticket_state for message in svc.list_messages(session, conversation_id)]
        return conversation.phase, states


def test_khep_vong_co_cho_duyet_roi_dong_dung_thread():
    """Nghiệm thu 2: tạo đề xuất → khóa → duyệt → thông báo về đúng thread → đóng."""
    ticket_id = f"TCK-SEAM-EXEC-{uuid4().hex[:6].upper()}"
    proposal_id = f"RP-SEAM-EXEC-{uuid4().hex[:6].upper()}"
    conversation_id = _open_thread_for(ticket_id)
    proposal = _proposal(proposal_id, ticket_id)

    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": CUSTOMER,
            "authenticated_user_id": CUSTOMER,
            "category": "tien_chua_ve",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": proposal.model_dump(mode="json"),
        },
    )
    register_proposal(proposal)

    phase, states = _snapshot(conversation_id)
    assert phase is ConversationPhase.LOCKED
    assert states == [None, TicketState.PENDING_APPROVAL.value]

    approve_proposal(proposal_id, approver_id="nv_101")
    execute_proposal(proposal_id, idempotency_key=f"KEY-{proposal_id}")

    phase, states = _snapshot(conversation_id)
    assert phase is ConversationPhase.ENDED
    assert states[-1] == TicketState.EXECUTED.value

    with SessionLocal() as session:
        assert svc.get_conversation(session, conversation_id).ended_at is not None
        with pytest.raises(svc.ConversationEndedError):
            svc.append_message(session, conversation_id, role=MessageRole.CUSTOMER, body="Cảm ơn bạn")


def test_thuc_thi_lai_cung_de_xuat_khong_de_message_trung():
    """Engine chạy lại không đẻ message trùng — idempotency của seam S-12."""
    ticket_id = f"TCK-SEAM-IDEM-{uuid4().hex[:6].upper()}"
    proposal_id = f"RP-SEAM-IDEM-{uuid4().hex[:6].upper()}"
    conversation_id = _open_thread_for(ticket_id)
    proposal = _proposal(proposal_id, ticket_id)

    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": CUSTOMER,
            "authenticated_user_id": CUSTOMER,
            "category": "tien_chua_ve",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": proposal.model_dump(mode="json"),
        },
    )
    register_proposal(proposal)
    approve_proposal(proposal_id, approver_id="nv_101")
    execute_proposal(proposal_id, idempotency_key=f"KEY-{proposal_id}")
    execute_proposal(proposal_id, idempotency_key=f"KEY-{proposal_id}")

    _, states = _snapshot(conversation_id)
    assert states.count(TicketState.EXECUTED.value) == 1


def test_ticket_den_tu_form_khong_lam_hong_luong_duyet():
    """Ticket không có thread đi hết luồng bình thường — không đẩy, không lỗi."""
    ticket_id = f"TCK-SEAM-FORM-{uuid4().hex[:6].upper()}"
    proposal_id = f"RP-SEAM-FORM-{uuid4().hex[:6].upper()}"
    proposal = _proposal(proposal_id, ticket_id)

    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": CUSTOMER,
            "authenticated_user_id": CUSTOMER,
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": proposal.model_dump(mode="json"),
        },
    )
    register_proposal(proposal)
    approve_proposal(proposal_id, approver_id="nv_101")
    result = execute_proposal(proposal_id, idempotency_key=f"KEY-{proposal_id}")

    assert result.status is ProposalStatus.EXECUTED
    with SessionLocal() as session:
        assert svc.get_conversation_by_ticket(session, ticket_id) is None

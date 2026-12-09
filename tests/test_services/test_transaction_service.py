"""Đường ghi lớp giao dịch: P2P, thanh toán merchant, ví liên kết.

Điểm phải chứng minh: giao dịch sinh ra ở đây **nuôi được các nhánh của
engine**. Nếu không thì tính năng giao dịch chỉ là một form đẹp, và demo lại
quay về seed JSON.
"""

import importlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from src.models.transaction import Account, AccountStatus, TransactionStatus
from src.services.db import init_db, seed_database
from src.services.ledger_service import SUSPENSE_ACCOUNT_ID, ledger_balance, reconcile
from src.services.partner_bank_service import partner_bank_service
from src.services.transaction_service import (
    InvalidAmountError,
    MerchantNotFoundError,
    TransactionServiceError,
    TransferOutcome,
    UnknownLinkedWalletError,
    WalletNotFoundError,
    create_payment,
    create_transfer,
)


@pytest.fixture
def wallet_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'wallet.db'}")
    init_db(engine)
    seed_database(engine)
    return engine


@pytest.fixture
def session(wallet_db):
    with sessionmaker(bind=wallet_db)() as db_session:
        yield db_session


@pytest.fixture
def engine_tools(wallet_db, monkeypatch):
    """Trỏ 5 tool điều tra vào chính DB vừa sinh giao dịch."""
    factory = sessionmaker(bind=wallet_db)
    for module_name in (
        "src.agents.tools.get_transaction_status",
        "src.agents.tools.get_transaction_history",
        "src.agents.tools.check_duplicate_transaction",
        "src.agents.tools.check_partner_bank_status",
        "src.agents.tools.check_fraud_signal",
    ):
        monkeypatch.setattr(importlib.import_module(module_name), "SessionLocal", factory)
    return factory


def _balance(session, account_id: str) -> Decimal:
    return Decimal(str(session.get(Account, account_id).balance))


def _total(session) -> Decimal:
    return sum(Decimal(str(a.balance)) for a in session.scalars(select(Account)).all())


# --------------------------------------------------------------- P2P nội bộ


def test_chuyen_100k_a_sang_b_hai_so_du_doi_dung_va_ledger_can(session):
    """Nghiệm thu: chuyển 100k, hai số dư đổi đúng, sổ cân."""
    before_sender = _balance(session, "acc_882")
    before_recipient = _balance(session, "acc_777")

    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        recipient_customer_id="cus_777",
        amount=100_000,
    )
    session.commit()

    assert movement.accepted
    assert movement.transaction.status is TransactionStatus.SUCCESS
    assert movement.transaction.money_deducted is True
    assert _balance(session, "acc_882") == before_sender - 100_000
    assert _balance(session, "acc_777") == before_recipient + 100_000
    assert reconcile(session).is_clean


def test_giao_dich_va_journal_nam_cung_mot_transaction_db(wallet_db):
    """Rollback là mất cả hai. Không có ca giao dịch tồn tại mà thiếu bút toán."""
    factory = sessionmaker(bind=wallet_db)
    with factory() as writing:
        movement = create_transfer(
            writing,
            sender_customer_id="cus_882",
            recipient_customer_id="cus_777",
            amount=250_000,
        )
        tx_id = movement.transaction.tx_id
        writing.rollback()

    with factory() as reading:
        from src.models.transaction import Transaction

        assert reading.get(Transaction, tx_id) is None
        assert _balance(reading, "acc_882") == Decimal(12_500_000)
        assert reconcile(reading).is_clean


def test_tien_khong_boc_hoi_qua_bat_ky_ket_cuc_nao(session):
    """Hệ đóng: tổng số dư mọi tài khoản không đổi qua mọi giao dịch."""
    before = _total(session)

    create_transfer(session, sender_customer_id="cus_882", recipient_customer_id="cus_777", amount=100_000)
    create_transfer(
        session,
        sender_customer_id="cus_882",
        linked_wallet_provider="vi_momo",
        amount=200_000,
    )
    create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=300_000,
        reference_code="DH-TOTAL",
        outcome=TransferOutcome.FAILED_AFTER_DEBIT,
    )
    session.commit()

    assert _total(session) == before == 0


@pytest.mark.parametrize(
    ("outcome", "expected_status", "expected_deducted"),
    [
        (TransferOutcome.SUCCESS, TransactionStatus.SUCCESS, True),
        (TransferOutcome.BLOCKED_BEFORE_DEBIT, TransactionStatus.FAILED, False),
        (TransferOutcome.FAILED_AFTER_DEBIT, TransactionStatus.FAILED, True),
        (TransferOutcome.SENT_TO_PARTNER, TransactionStatus.PROCESSING, True),
        (TransferOutcome.QUEUED, TransactionStatus.PENDING, True),
    ],
)
def test_moi_ket_cuc_anh_xa_dung_status_va_money_deducted(session, outcome, expected_status, expected_deducted):
    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        recipient_customer_id="cus_777",
        amount=50_000,
        outcome=outcome,
    )
    session.commit()

    assert movement.transaction.status is expected_status
    assert movement.transaction.money_deducted is expected_deducted
    assert reconcile(session).is_clean


def test_ghi_no_xong_roi_hong_thi_tien_treo_o_suspense(session):
    """Đây chính là nguồn tài trợ của rollback_ky_thuat khi khách khiếu nại."""
    before_suspense = _balance(session, SUSPENSE_ACCOUNT_ID)

    create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=750_000,
        reference_code="DH-TREO",
        outcome=TransferOutcome.FAILED_AFTER_DEBIT,
    )
    session.commit()

    assert _balance(session, SUSPENSE_ACCOUNT_ID) == before_suspense + 750_000


# ------------------------------------------------------------------- chặn


def test_so_du_thieu_bi_chan_truoc_ghi_no_nhung_van_vao_lich_su(session):
    """Khách phải thấy lần thử hỏng trong lịch sử ví thì mới khiếu nại nó được."""
    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        recipient_customer_id="cus_777",
        amount=999_000_000,
    )
    session.commit()

    assert movement.accepted is False
    assert movement.rejected_reason == "INSUFFICIENT_BALANCE"
    assert movement.transaction.status is TransactionStatus.FAILED
    assert movement.transaction.money_deducted is False
    assert movement.journal_id is None
    assert _balance(session, "acc_882") == Decimal(12_500_000)


def test_tai_khoan_khoa_bi_chan_truoc_ghi_no(session):
    session.get(Account, "acc_882").status = AccountStatus.LOCKED
    session.flush()

    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        recipient_customer_id="cus_777",
        amount=10_000,
    )

    assert movement.rejected_reason == "ACCOUNT_LOCKED"
    assert movement.transaction.money_deducted is False


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"sender_customer_id": "cus_882", "recipient_customer_id": "cus_777", "amount": 0}, InvalidAmountError),
        ({"sender_customer_id": "cus_khong_co", "recipient_customer_id": "cus_777", "amount": 1}, WalletNotFoundError),
        ({"sender_customer_id": "cus_882", "recipient_customer_id": "cus_khong_co", "amount": 1}, WalletNotFoundError),
        ({"sender_customer_id": "cus_882", "recipient_customer_id": "cus_882", "amount": 1}, TransactionServiceError),
        ({"sender_customer_id": "cus_882", "amount": 1}, TransactionServiceError),
        (
            {"sender_customer_id": "cus_882", "linked_wallet_provider": "vi_khong_co", "amount": 1},
            UnknownLinkedWalletError,
        ),
    ],
)
def test_dau_vao_sai_bi_chan_va_khong_ghi_gi(session, kwargs, expected):
    with pytest.raises(expected):
        create_transfer(session, **kwargs)


def test_merchant_khong_ton_tai_bi_chan(session):
    with pytest.raises(MerchantNotFoundError):
        create_payment(
            session,
            customer_id="cus_882",
            merchant_id="m_khong_co",
            amount=1000,
            reference_code="DH-1",
        )


# -------------------------------------------------------------- ví liên kết


@pytest.mark.parametrize("partner_status", ["delayed", "failed_at_partner", "on_time"])
def test_chuyen_toi_vi_lien_ket_giu_duong_doi_tac_song(session, partner_status):
    """Bỏ nạp/rút làm B3/B4/B5 chết. Ví liên kết là thứ giữ chúng sống."""
    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        linked_wallet_provider="vi_momo",
        amount=400_000,
        partner_status=partner_status,
    )
    session.commit()

    assert movement.transaction.status is TransactionStatus.PROCESSING
    assert movement.transaction.money_deducted is True
    # Tiền rời ví khách nhưng chưa tới đích → treo ở suspense.
    assert ledger_balance(session, SUSPENSE_ACCOUNT_ID) == Decimal(20_000_000) + 400_000
    # Và adapter đối tác đã có cái để trả lời cho đúng tx_id này.
    assert partner_bank_service.check_status(movement.transaction.tx_id)["partner_status"] == partner_status


def test_chuyen_toi_vi_lien_ket_bi_chan_thi_khong_dang_ky_voi_doi_tac(session):
    movement = create_transfer(
        session,
        sender_customer_id="cus_882",
        linked_wallet_provider="vi_momo",
        amount=999_000_000,
    )

    assert movement.rejected_reason == "INSUFFICIENT_BALANCE"
    # Lệnh chưa đi đâu cả thì không có gì để hỏi đối tác.
    assert partner_bank_service.check_status(movement.transaction.tx_id)["partner_status"] == "on_time"


# ------------------------------------- lớp giao dịch nuôi được nhánh engine


@pytest.mark.asyncio
async def test_bam_hai_lan_sinh_duplicate_ma_engine_phan_loai_dung(session, engine_tools):
    """Thanh toán merchant bấm hai lần → C1 `trung_lap_ky_thuat`."""
    from src.agents.nodes.decision_nodes import investigate_and_classify_node

    created_at = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)
    first = create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=600_000,
        reference_code="DH-DOUBLE-TAP",
        created_at=created_at,
    )
    create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=600_000,
        reference_code="DH-DOUBLE-TAP",
        created_at=created_at + timedelta(seconds=8),
    )
    session.commit()

    result = await investigate_and_classify_node(
        {
            "ticket_id": "TCK-DOUBLE-TAP",
            "customer_id": "cus_882",
            "authenticated_user_id": "cus_882",
            "account_id": "acc_882",
            "tx_id": first.transaction.tx_id,
            "category": "tru_tien_hai_lan",
            "form_data": {"otp_verified": True, "account_id": "acc_882"},
            "state": "INVESTIGATING",
            "activity_logs": [],
        }
    )

    assert result["classification"] == "trung_lap_ky_thuat"
    assert result["decision_trace"]["rule_id"] == "C1"


@pytest.mark.asyncio
async def test_hold_chua_release_khong_phai_trung_lap(session, engine_tools):
    """Cùng số tiền nhưng khác mã đơn → C3, không phải C1. Ca phân biệt giá trị nhất."""
    from src.agents.nodes.decision_nodes import investigate_and_classify_node

    created_at = datetime(2026, 8, 10, 10, 0, tzinfo=UTC)
    payment = create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=600_000,
        reference_code="DH-THAT",
        created_at=created_at,
    )
    create_payment(
        session,
        customer_id="cus_882",
        merchant_id="m_772",
        amount=600_000,
        reference_code="DH-HOLD",
        created_at=created_at + timedelta(seconds=30),
    )
    session.commit()

    result = await investigate_and_classify_node(
        {
            "ticket_id": "TCK-HOLD",
            "customer_id": "cus_882",
            "authenticated_user_id": "cus_882",
            "account_id": "acc_882",
            "tx_id": payment.transaction.tx_id,
            "category": "tru_tien_hai_lan",
            "form_data": {"otp_verified": True, "account_id": "acc_882"},
            "state": "INVESTIGATING",
            "activity_logs": [],
        }
    )

    assert result["classification"] == "khong_du_can_cu"
    assert result["decision_trace"]["rule_id"] == "C3"


@pytest.mark.asyncio
async def test_co_is_simulated_khong_lam_doi_quyet_dinh_cua_engine(session, engine_tools):
    """Ràng buộc 4: cờ dùng để LỌC lúc thống kê, không dùng để RẼ NHÁNH lúc xử lý."""
    from src.agents.nodes.decision_nodes import investigate_and_classify_node

    outcomes = {}
    for index, is_simulated in enumerate((False, True)):
        movement = create_payment(
            session,
            customer_id="cus_882",
            merchant_id="m_772",
            amount=850_000,
            reference_code=f"DH-SIM-{index}",
            outcome=TransferOutcome.FAILED_AFTER_DEBIT,
            is_simulated=is_simulated,
        )
        session.commit()
        result = await investigate_and_classify_node(
            {
                "ticket_id": f"TCK-SIM-{index}",
                "customer_id": "cus_882",
                "authenticated_user_id": "cus_882",
                "account_id": "acc_882",
                "tx_id": movement.transaction.tx_id,
                "category": "tien_chua_ve",
                "form_data": {"otp_verified": True, "account_id": "acc_882"},
                "state": "INVESTIGATING",
                "activity_logs": [],
            }
        )
        outcomes[is_simulated] = (
            result["classification"],
            result["clause_code"],
            result["state"],
            result["decision_trace"]["rule_id"],
        )

    assert outcomes[True] == outcomes[False]
    assert outcomes[True][3] == "B1"

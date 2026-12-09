"""Sổ cái bút toán kép: bất biến I1, I2, ánh xạ nguồn tài trợ và đối soát."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from src.models.ledger import LedgerDirection, LedgerEntry
from src.models.transaction import Account, AccountStatus, AccountType
from src.services import ledger_service
from src.services.db import init_db, seed_database
from src.services.ledger_service import (
    OPENING_ACCOUNT_ID,
    OPERATOR_ACCOUNT_ID,
    SUSPENSE_ACCOUNT_ID,
    InsufficientFundingError,
    JournalLine,
    LedgerAccountNotFoundError,
    LedgerError,
    UnbalancedJournalError,
    ensure_opening_balances,
    has_refund_journal,
    journal_entries,
    ledger_balance,
    post_journal,
    post_refund,
    post_transfer,
    reconcile,
)


@pytest.fixture
def ledger_db(tmp_path):
    """Một hệ đóng đã seed: tài khoản, giao dịch và bút toán mở sổ."""
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}")
    init_db(engine)
    seed_database(engine)
    return engine


@pytest.fixture
def session(ledger_db):
    factory = sessionmaker(bind=ledger_db)
    with factory() as db_session:
        yield db_session


def _balance(session: Session, account_id: str) -> Decimal:
    account = session.get(Account, account_id)
    assert account is not None
    return Decimal(str(account.balance))


# ---------------------------------------------------------------- I1 lúc ghi


def test_chuyen_100k_sinh_dung_hai_but_toan_can_nhau(session):
    """Nghiệm thu bước 2: chuyển 100k A→B, 2 bút toán, journal cân, I2 đúng cả hai đầu."""
    before_source = _balance(session, "acc_882")
    before_target = _balance(session, "acc_777")

    journal_id = post_transfer(
        session,
        from_account_id="acc_882",
        to_account_id="acc_777",
        amount=100_000,
    )
    session.commit()

    entries = journal_entries(session, journal_id)
    assert len(entries) == 2

    debit = sum(e.amount for e in entries if e.direction is LedgerDirection.DEBIT)
    credit = sum(e.amount for e in entries if e.direction is LedgerDirection.CREDIT)
    assert debit == credit == Decimal(100_000)

    assert _balance(session, "acc_882") == before_source - 100_000
    assert _balance(session, "acc_777") == before_target + 100_000
    assert ledger_balance(session, "acc_882") == _balance(session, "acc_882")
    assert ledger_balance(session, "acc_777") == _balance(session, "acc_777")


def test_balance_after_ghi_lai_so_du_ngay_sau_but_toan(session):
    journal_id = post_transfer(session, from_account_id="acc_882", to_account_id="acc_777", amount=250_000)
    session.commit()

    for entry in journal_entries(session, journal_id):
        assert entry.balance_after == _balance(session, entry.account_id)


def test_journal_lech_bi_tu_choi_ngay_luc_ghi(session):
    """I1 canh lúc ghi, không đợi job đối soát mới phát hiện."""
    with pytest.raises(UnbalancedJournalError, match="I1"):
        post_journal(
            session,
            [
                JournalLine("acc_882", LedgerDirection.DEBIT, Decimal(100_000)),
                JournalLine("acc_777", LedgerDirection.CREDIT, Decimal(90_000)),
            ],
        )


def test_mot_ve_khong_phai_la_but_toan_kep(session):
    with pytest.raises(UnbalancedJournalError):
        post_journal(session, [JournalLine("acc_882", LedgerDirection.DEBIT, Decimal(100_000))])


def test_so_tien_am_bi_tu_choi_vi_huong_nam_o_direction(session):
    with pytest.raises(UnbalancedJournalError, match="phải dương"):
        post_journal(
            session,
            [
                JournalLine("acc_882", LedgerDirection.DEBIT, Decimal(-100)),
                JournalLine("acc_777", LedgerDirection.CREDIT, Decimal(-100)),
            ],
        )


def test_tai_khoan_khong_ton_tai_bi_chan(session):
    with pytest.raises(LedgerAccountNotFoundError):
        post_transfer(session, from_account_id="acc_882", to_account_id="acc_khong_co", amount=1000)


def test_nguon_va_dich_trung_nhau_bi_chan(session):
    with pytest.raises(LedgerError):
        post_transfer(session, from_account_id="acc_882", to_account_id="acc_882", amount=1000)


def test_post_journal_khong_tu_commit(ledger_db):
    """Ghi sổ nằm trong transaction của người gọi — rollback là mất sạch.

    Đây là thứ giữ cho `EXECUTED` và bút toán không bao giờ tách rời nhau.
    """
    factory = sessionmaker(bind=ledger_db)
    with factory() as writing:
        post_transfer(writing, from_account_id="acc_882", to_account_id="acc_777", amount=500_000)
        writing.rollback()

    with factory() as reading:
        assert _balance(reading, "acc_882") == Decimal(12_500_000)
        assert reading.scalar(select(LedgerEntry).where(LedgerEntry.amount == 500_000)) is None


# ---------------------------------------------------- ánh xạ nguồn tài trợ §5


def test_rollback_ky_thuat_ghi_no_acc_suspense(session):
    before = _balance(session, SUSPENSE_ACCOUNT_ID)

    posting = post_refund(
        session,
        option="rollback_ky_thuat",
        amount=300_000,
        destination_account_id="acc_882",
        proposal_id="RP-TEST01",
        tx_id="GD-1001",
    )
    session.commit()

    assert posting.funding_account_id == SUSPENSE_ACCOUNT_ID
    assert posting.merchant_shortfall is False
    assert _balance(session, SUSPENSE_ACCOUNT_ID) == before - 300_000


@pytest.mark.parametrize("option", ["hoan_tien_giao_dich_trung", "hoan_tien_dich_vu_loi"])
def test_hoan_tien_merchant_ghi_no_tai_khoan_merchant(session, option):
    before = _balance(session, "m_772")

    posting = post_refund(
        session,
        option=option,
        amount=1_000_000,
        destination_account_id="acc_882",
        merchant_id="m_772",
        proposal_id="RP-TEST02",
    )
    session.commit()

    assert posting.funding_account_id == "m_772"
    assert _balance(session, "m_772") == before - 1_000_000


def test_option_ngoai_bang_anh_xa_roi_ve_nguon_merchant(session):
    """Nhãn `option` cũ của v1 còn trong dữ liệu đang chạy, không được chặn hoàn tiền.

    Bút toán kép mới là thứ chặn việc tạo tiền, và nó vẫn cân dù nhãn có lạ.
    Nhưng đây là dấu hiệu dữ liệu chưa dọn nên service phải kêu lên.
    """
    merchant_before = _balance(session, "m_772")

    posting = post_refund(
        session,
        option="hoan_tien",
        amount=1000,
        destination_account_id="acc_882",
        merchant_id="m_772",
    )
    session.commit()

    assert posting.funding_account_id == "m_772"
    assert _balance(session, "m_772") == merchant_before - 1000
    assert reconcile(session).is_clean


def test_khong_co_tai_khoan_merchant_thi_operator_ung_ra(session):
    """Thiếu tài khoản merchant xử như merchant thiếu tiền: khách vẫn được hoàn.

    Không có chỗ ghi nợ khoản phải thu thì không ghi journal thứ hai — ghi một
    vế lẻ để "cho có" sẽ phá I1 ngay tại journal đó.
    """
    customer_before = _balance(session, "acc_882")
    operator_before = _balance(session, OPERATOR_ACCOUNT_ID)

    posting = post_refund(
        session,
        option="hoan_tien_dich_vu_loi",
        amount=1000,
        destination_account_id="acc_882",
        merchant_id=None,
    )
    session.commit()

    assert posting.merchant_shortfall is True
    assert posting.funding_account_id == OPERATOR_ACCOUNT_ID
    assert posting.receivable_journal_id is None
    assert _balance(session, "acc_882") == customer_before + 1000
    assert _balance(session, OPERATOR_ACCOUNT_ID) == operator_before - 1000
    assert reconcile(session).is_clean


def test_tai_khoan_nghiep_vu_khong_bao_gio_la_dich_hoan_tien(session):
    with pytest.raises(LedgerError, match="đích hoàn tiền"):
        post_refund(
            session,
            option="rollback_ky_thuat",
            amount=1000,
            destination_account_id=SUSPENSE_ACCOUNT_ID,
        )


def test_khach_het_tien_van_duoc_hoan_tien(session):
    """Lỗi v1: kiểm số dư trên ví khách nên khách hết tiền thì không được hoàn."""
    account = session.get(Account, "acc_882")
    post_transfer(session, from_account_id="acc_882", to_account_id="acc_777", amount=account.balance)
    session.flush()
    assert _balance(session, "acc_882") == 0

    post_refund(
        session,
        option="rollback_ky_thuat",
        amount=750_000,
        destination_account_id="acc_882",
        proposal_id="RP-TEST03",
    )
    session.commit()

    assert _balance(session, "acc_882") == 750_000


def test_merchant_thieu_tien_van_hoan_cho_khach_va_ghi_khoan_phai_thu(session):
    """Khách không liên quan tới việc merchant thiếu tiền."""
    drained = _balance(session, "m_772") - 200_000
    post_transfer(session, from_account_id="m_772", to_account_id="acc_777", amount=drained)
    session.flush()
    assert _balance(session, "m_772") == 200_000
    customer_before = _balance(session, "acc_882")
    operator_before = _balance(session, OPERATOR_ACCOUNT_ID)

    posting = post_refund(
        session,
        option="hoan_tien_giao_dich_trung",
        amount=1_000_000,
        destination_account_id="acc_882",
        merchant_id="m_772",
        proposal_id="RP-TEST04",
    )
    session.commit()

    assert posting.merchant_shortfall is True
    assert posting.funding_account_id == OPERATOR_ACCOUNT_ID
    assert posting.receivable_journal_id is not None
    # Khách nhận đủ tiền.
    assert _balance(session, "acc_882") == customer_before + 1_000_000
    # Operator ứng ra rồi ghi nhận khoản phải thu nên về mốc cũ.
    assert _balance(session, OPERATOR_ACCOUNT_ID) == operator_before
    # Số dư âm của merchant chính là khoản đang nợ.
    assert _balance(session, "m_772") == Decimal(200_000) - 1_000_000
    assert reconcile(session).is_clean


def test_suspense_thieu_tien_thi_dung_lai(session):
    """Tiền treo ở suspense là tiền đã trừ khỏi ví khách. Thiếu = sổ sai từ trước."""
    drained = _balance(session, SUSPENSE_ACCOUNT_ID) - 1000
    post_transfer(session, from_account_id=SUSPENSE_ACCOUNT_ID, to_account_id=OPERATOR_ACCOUNT_ID, amount=drained)
    session.flush()

    with pytest.raises(InsufficientFundingError, match="INSUFFICIENT_BALANCE_SOURCE"):
        post_refund(
            session,
            option="rollback_ky_thuat",
            amount=500_000,
            destination_account_id="acc_882",
        )


def test_has_refund_journal_kiem_duoc_giao_dich_da_hoan(session):
    assert has_refund_journal(session, "GD-1001") is False

    post_refund(
        session,
        option="rollback_ky_thuat",
        amount=100_000,
        destination_account_id="acc_882",
        proposal_id="RP-TEST05",
        tx_id="GD-1001",
    )
    session.commit()

    assert has_refund_journal(session, "GD-1001") is True
    assert has_refund_journal(session, "GD-2002") is False


# ------------------------------------------------------------- đối soát I1/I2


def test_doi_soat_he_vua_seed_la_sach(session):
    report = reconcile(session)

    assert report.is_clean
    assert report.unbalanced_journals == ()
    assert report.balance_discrepancies == ()


def test_tong_moi_tai_khoan_trong_he_dong_luon_bang_khong(session):
    """Hệ đóng: tiền chỉ vào qua seed, nên tổng số dư mọi tài khoản là 0."""
    post_transfer(session, from_account_id="acc_882", to_account_id="m_772", amount=1_234_000)
    session.commit()

    total = sum(Decimal(str(account.balance)) for account in session.scalars(select(Account)).all())
    assert total == 0


def test_doi_soat_bat_lech_i2_va_khong_tu_sua(session):
    """Lệch → cảnh báo. Tự đồng bộ lại là xóa mất dấu vết của lỗi gốc."""
    account = session.get(Account, "acc_882")
    account.balance = Decimal(str(account.balance)) + 999
    session.commit()

    report = reconcile(session)

    assert not report.is_clean
    assert report.flagged_account_ids == ("acc_882",)
    discrepancy = report.balance_discrepancies[0]
    assert discrepancy.difference == 999
    # Số dư vẫn nguyên trạng thái lệch sau khi đối soát.
    assert _balance(session, "acc_882") == discrepancy.cached_balance


def test_doi_soat_bat_journal_lech_i1(session):
    """Bút toán lẻ vế lọt vào DB bằng đường khác vẫn bị job đối soát tóm."""
    session.add(
        LedgerEntry(
            entry_id="entry-lech",
            journal_id="journal-lech",
            tx_id=None,
            proposal_id=None,
            account_id="acc_882",
            direction=LedgerDirection.CREDIT,
            amount=Decimal(50_000),
            balance_after=Decimal(0),
            created_at=datetime.now(UTC),
        )
    )
    session.commit()

    report = reconcile(session)

    assert "journal-lech" in report.unbalanced_journals


def test_doi_soat_ghi_log_ledger_reconcile(session, monkeypatch):
    recorded: list[dict] = []
    monkeypatch.setattr(
        ledger_service,
        "log_activity",
        lambda **kwargs: recorded.append(kwargs),
    )

    reconcile(session)

    assert [entry["action"] for entry in recorded] == ["ledger_reconcile"]


# ------------------------------------------------------------- mở sổ & bền bỉ


def test_mo_so_chay_lai_khong_sinh_them_but_toan(session):
    before = len(list(session.scalars(select(LedgerEntry)).all()))

    assert ensure_opening_balances(session) == []
    session.commit()

    assert len(list(session.scalars(select(LedgerEntry)).all())) == before


def test_acc_opening_giu_dung_am_tong_tien_da_phat_hanh(session):
    issued = sum(
        Decimal(str(account.balance))
        for account in session.scalars(select(Account).where(Account.account_id != OPENING_ACCOUNT_ID)).all()
    )

    assert _balance(session, OPENING_ACCOUNT_ID) == -issued


def test_tat_may_giua_chung_bat_lai_so_du_van_khop_ledger(ledger_db, tmp_path):
    """Nghiệm thu bước 2: khởi động lại không làm số dư lệch khỏi sổ."""
    factory = sessionmaker(bind=ledger_db)
    with factory() as writing:
        post_transfer(writing, from_account_id="acc_882", to_account_id="acc_777", amount=1_500_000)
        writing.commit()
    ledger_db.dispose()

    reopened = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}")
    init_db(reopened)
    with sessionmaker(bind=reopened)() as session:
        report = reconcile(session)
        assert report.is_clean
        assert _balance(session, "acc_882") == Decimal(11_000_000)
        assert ledger_balance(session, "acc_882") == Decimal(11_000_000)


def test_tai_khoan_nghiep_vu_duoc_seed_dung_loai(session):
    for account_id in (SUSPENSE_ACCOUNT_ID, OPERATOR_ACCOUNT_ID, OPENING_ACCOUNT_ID):
        account = session.get(Account, account_id)
        assert account is not None, account_id
        assert account.type is AccountType.SYSTEM
        assert account.status is AccountStatus.ACTIVE
        assert account.customer_id is None

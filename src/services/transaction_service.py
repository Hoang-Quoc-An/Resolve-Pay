"""Đường ghi của lớp giao dịch: chuyển tiền P2P và thanh toán merchant.

Đặc tả: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md`. Sổ sách: ADR-005.

v1 không có đường tạo giao dịch — mọi giao dịch đến từ seed. Đây là service mà
`POST /transfers` và `POST /payments` gọi: nó ghi **bản ghi `transaction` và
journal trong cùng một transaction DB**. Tách hai việc đó ra là mở cửa cho
giao dịch tồn tại mà không có bút toán, đúng cái lỗi mà sổ cái sinh ra để chặn.

Service không commit. Người gọi sở hữu transaction và quyết định khi nào chốt.

**Tiền không bốc hơi giữa đường.** Mọi kết cục có ghi nợ đều chuyển tiền sang
`acc_suspense`; ví khách giảm thì một tài khoản khác phải tăng. `acc_suspense`
vì thế đúng là "tiền đã trừ khỏi ví khách nhưng chưa tới đích" — và cũng chính
là nguồn tài trợ của `rollback_ky_thuat` khi khách khiếu nại đúng ca đó.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy.orm import Session

from src.models.transaction import Account, AccountStatus, Transaction, TransactionStatus
from src.services.ledger_service import SUSPENSE_ACCOUNT_ID, post_transfer
from src.services.partner_bank_service import (
    LINKED_WALLET_PROVIDERS,
    PartnerStatus,
    partner_bank_service,
)
from src.services.transaction_repository import TransactionRepository

TX_ID_PREFIX: Final = "GD-"


class TransferOutcome(StrEnum):
    """Kết cục của một lệnh chuyển tiền — §3 của doc nghiệp vụ.

    Enum `transaction.status` giữ nguyên của v1, không thêm giá trị. Cái thêm
    ở đây là **cách một lệnh kết thúc**, và mỗi cách ứng với đúng một cặp
    `(status, money_deducted)`.
    """

    SUCCESS = "success"
    BLOCKED_BEFORE_DEBIT = "blocked_before_debit"
    FAILED_AFTER_DEBIT = "failed_after_debit"
    SENT_TO_PARTNER = "sent_to_partner"
    QUEUED = "queued"


#: `TransferOutcome` → `(status, money_deducted, có ghi nợ ví nguồn không)`.
_OUTCOME_MAP: Final[dict[TransferOutcome, tuple[TransactionStatus, bool, bool]]] = {
    TransferOutcome.SUCCESS: (TransactionStatus.SUCCESS, True, True),
    TransferOutcome.BLOCKED_BEFORE_DEBIT: (TransactionStatus.FAILED, False, False),
    TransferOutcome.FAILED_AFTER_DEBIT: (TransactionStatus.FAILED, True, True),
    TransferOutcome.SENT_TO_PARTNER: (TransactionStatus.PROCESSING, True, True),
    TransferOutcome.QUEUED: (TransactionStatus.PENDING, True, True),
}


class TransactionServiceError(ValueError):
    """Lỗi cấu trúc: không ghi gì cả, người gọi sửa đầu vào rồi gọi lại."""

    error_code = "TRANSACTION_INVALID"


class WalletNotFoundError(TransactionServiceError):
    error_code = "WALLET_NOT_FOUND"


class MerchantNotFoundError(TransactionServiceError):
    error_code = "MERCHANT_NOT_FOUND"


class InvalidAmountError(TransactionServiceError):
    error_code = "INVALID_AMOUNT"


class UnknownLinkedWalletError(TransactionServiceError):
    error_code = "UNKNOWN_LINKED_WALLET"


@dataclass(frozen=True)
class MoneyMovement:
    """Kết quả một lệnh chuyển tiền đã ghi vào session."""

    transaction: Transaction
    journal_id: str | None
    #: Đặt khi lệnh bị chặn trước khi ghi nợ. Bản ghi `transaction` **vẫn được
    #: ghi** với `FAILED` + `money_deducted=false` — khách phải thấy được lần
    #: thử hỏng đó trong lịch sử ví thì mới khiếu nại nó được (nhánh B2).
    rejected_reason: str | None = None

    @property
    def accepted(self) -> bool:
        return self.rejected_reason is None


def _new_tx_id() -> str:
    return f"{TX_ID_PREFIX}{uuid.uuid4().hex[:10].upper()}"


def _reject_reason(source: Account, amount: Decimal) -> str | None:
    if source.status is not AccountStatus.ACTIVE:
        return "ACCOUNT_LOCKED"
    if Decimal(str(source.balance)) < amount:
        return "INSUFFICIENT_BALANCE"
    return None


def _record(
    session: Session,
    *,
    outcome: TransferOutcome,
    source: Account,
    destination_account_id: str | None,
    owner_id: str,
    counterparty_id: str | None,
    merchant_id: str | None,
    reference_code: str | None,
    amount: Decimal,
    created_at: datetime,
    is_simulated: bool,
) -> MoneyMovement:
    """Ghi bản ghi giao dịch và journal của nó trong cùng một transaction DB."""
    repository = TransactionRepository(session)
    status, money_deducted, debits_source = _OUTCOME_MAP[outcome]

    rejected_reason = _reject_reason(source, amount) if debits_source else None
    if rejected_reason is not None:
        # Số dư thiếu hoặc tài khoản khóa → chặn trước khi ghi nợ, không journal.
        status, money_deducted, debits_source = _OUTCOME_MAP[TransferOutcome.BLOCKED_BEFORE_DEBIT]

    transaction = repository.create_transaction(
        tx_id=_new_tx_id(),
        owner_id=owner_id,
        counterparty_id=counterparty_id,
        status=status,
        amount=amount,
        merchant_id=merchant_id,
        reference_code=reference_code,
        money_deducted=money_deducted,
        created_at=created_at,
        is_simulated=is_simulated,
    )

    journal_id = None
    if debits_source:
        # Đích của bút toán là nơi tiền thật sự nằm sau lệnh này: tới đích khi
        # thành công, còn treo ở suspense khi lệnh chưa hoặc không tới nơi.
        credited = destination_account_id if outcome is TransferOutcome.SUCCESS else SUSPENSE_ACCOUNT_ID
        journal_id = post_transfer(
            session,
            from_account_id=source.account_id,
            to_account_id=str(credited),
            amount=amount,
            tx_id=transaction.tx_id,
            created_at=created_at,
        )

    return MoneyMovement(transaction=transaction, journal_id=journal_id, rejected_reason=rejected_reason)


def create_transfer(
    session: Session,
    *,
    sender_customer_id: str,
    amount: Decimal | int,
    recipient_customer_id: str | None = None,
    linked_wallet_provider: str | None = None,
    outcome: TransferOutcome | None = None,
    partner_status: PartnerStatus = "delayed",
    reference_code: str | None = None,
    created_at: datetime | None = None,
    is_simulated: bool = False,
) -> MoneyMovement:
    """Chuyển tiền P2P: tới ví nội bộ, hoặc tới ví liên kết.

    Ví liên kết là đích P2P nằm ngoài hệ nhưng không phải nạp/rút ngân hàng.
    Lệnh đi đường này kết thúc ở `PROCESSING`, tiền treo ở `acc_suspense`, và
    `tx_id` được đăng ký với adapter đối tác để `check_partner_bank_status` có
    cái mà trả lời — đó là thứ giữ nhánh B3/B4/B5 sống trong hệ đóng.
    """
    value = Decimal(str(amount))
    if value <= 0:
        raise InvalidAmountError("Số tiền chuyển phải dương")
    if (recipient_customer_id is None) == (linked_wallet_provider is None):
        raise TransactionServiceError("Chọn đúng một đích: người nhận nội bộ hoặc ví liên kết")

    repository = TransactionRepository(session)
    source = repository.get_wallet_account(sender_customer_id)
    if source is None:
        raise WalletNotFoundError(f"Không tìm thấy ví của {sender_customer_id}")

    timestamp = created_at or datetime.now(UTC)

    if linked_wallet_provider is not None:
        if linked_wallet_provider not in LINKED_WALLET_PROVIDERS:
            raise UnknownLinkedWalletError(f"Ví liên kết không được hỗ trợ: {linked_wallet_provider}")
        movement = _record(
            session,
            outcome=outcome or TransferOutcome.SENT_TO_PARTNER,
            source=source,
            destination_account_id=None,
            owner_id=sender_customer_id,
            counterparty_id=None,
            merchant_id=None,
            reference_code=reference_code,
            amount=value,
            created_at=timestamp,
            is_simulated=is_simulated,
        )
        if movement.accepted:
            partner_bank_service.register_transfer(movement.transaction.tx_id, partner_status)
        return movement

    destination = repository.get_wallet_account(str(recipient_customer_id))
    if destination is None:
        raise WalletNotFoundError(f"Không tìm thấy ví của {recipient_customer_id}")
    if destination.account_id == source.account_id:
        raise TransactionServiceError("Không thể chuyển tiền cho chính mình")

    return _record(
        session,
        outcome=outcome or TransferOutcome.SUCCESS,
        source=source,
        destination_account_id=destination.account_id,
        owner_id=sender_customer_id,
        counterparty_id=recipient_customer_id,
        merchant_id=None,
        reference_code=reference_code,
        amount=value,
        created_at=timestamp,
        is_simulated=is_simulated,
    )


def create_payment(
    session: Session,
    *,
    customer_id: str,
    merchant_id: str,
    amount: Decimal | int,
    reference_code: str,
    outcome: TransferOutcome | None = None,
    created_at: datetime | None = None,
    is_simulated: bool = False,
) -> MoneyMovement:
    """Thanh toán merchant.

    `reference_code` là mã đơn hàng, và là thứ `check_duplicate_transaction`
    dùng để phân biệt "bấm hai lần" với "một khoản hold chưa release". Hai lệnh
    cùng mã đơn trong cửa sổ ±10 phút là trùng lặp; khác mã đơn thì không, dù
    số tiền có giống nhau.
    """
    value = Decimal(str(amount))
    if value <= 0:
        raise InvalidAmountError("Số tiền thanh toán phải dương")

    repository = TransactionRepository(session)
    source = repository.get_wallet_account(customer_id)
    if source is None:
        raise WalletNotFoundError(f"Không tìm thấy ví của {customer_id}")
    merchant = repository.get_merchant_account(merchant_id)
    if merchant is None:
        raise MerchantNotFoundError(f"Không tìm thấy merchant {merchant_id}")

    timestamp = created_at or datetime.now(UTC)
    return _record(
        session,
        outcome=outcome or TransferOutcome.SUCCESS,
        source=source,
        destination_account_id=merchant.account_id,
        owner_id=customer_id,
        counterparty_id=None,
        merchant_id=merchant.account_id,
        reference_code=reference_code,
        amount=value,
        created_at=timestamp,
        is_simulated=is_simulated,
    )

"""Shared read-only queries for transaction investigation tools."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.transaction import Account, AccountType, Transaction, TransactionStatus

ActivityLogHook = Callable[..., Any]
DEFAULT_DUPLICATE_WINDOW = timedelta(minutes=10)


def _input_hash(*values: object) -> str:
    payload = "\x1f".join(str(value) for value in values)
    return sha256(payload.encode("utf-8")).hexdigest()


class TransactionRepository:
    """Provide database queries shared by the read-only NV2 tools."""

    def __init__(self, session: Session, *, log_activity_hook: ActivityLogHook | None = None) -> None:
        self._session = session
        self._log_activity_hook = log_activity_hook

    def _log_query(self, *, action: str, inputs: tuple[object, ...], result_count: int) -> None:
        if self._log_activity_hook is None:
            return

        self._log_activity_hook(
            ticket_id=None,
            actor="SYSTEM",
            action=action,
            input_hash=_input_hash(*inputs),
            output_summary=f"result_count={result_count}",
            timestamp=datetime.now(UTC).isoformat(),
        )

    def get_transaction_by_tx_id(self, tx_id: str) -> Transaction | None:
        """Return one transaction by primary key."""
        transaction = self._session.scalar(select(Transaction).where(Transaction.tx_id == tx_id))
        self._log_query(
            action="repository.get_transaction_by_tx_id",
            inputs=(tx_id,),
            result_count=int(transaction is not None),
        )
        return transaction

    def get_account_by_account_id(self, account_id: str) -> Account | None:
        """Return one account by primary key."""
        account = self._session.scalar(select(Account).where(Account.account_id == account_id))
        self._log_query(
            action="repository.get_account_by_account_id",
            inputs=(account_id,),
            result_count=int(account is not None),
        )
        return account

    def get_account_by_customer_id(self, customer_id: str) -> Account | None:
        """Return the deterministic first account owned by a customer.

        The debug investigation endpoint uses this query to supply the same
        account context that Role 1 normally stores on a ticket.
        """
        account = self._session.scalar(
            select(Account).where(Account.customer_id == customer_id).order_by(Account.account_id).limit(1)
        )
        self._log_query(
            action="repository.get_account_by_customer_id",
            inputs=(customer_id,),
            result_count=int(account is not None),
        )
        return account

    def get_transaction_history(
        self,
        owner_id: str,
        start_at: datetime,
        end_at: datetime,
    ) -> list[Transaction]:
        """Return an owner's transactions within an inclusive time range."""
        if start_at > end_at:
            raise ValueError("start_at must be before or equal to end_at")

        statement = (
            select(Transaction)
            .where(
                Transaction.owner_id == owner_id,
                Transaction.created_at >= start_at,
                Transaction.created_at <= end_at,
            )
            .order_by(Transaction.created_at, Transaction.tx_id)
        )
        transactions = list(self._session.scalars(statement).all())
        self._log_query(
            action="repository.get_transaction_history",
            inputs=(owner_id, start_at.isoformat(), end_at.isoformat()),
            result_count=len(transactions),
        )
        return transactions

    def get_recent_transactions(self, owner_id: str, limit: int) -> list[Transaction]:
        """Return an owner's most recent transactions, newest first."""
        if limit < 1:
            raise ValueError("limit must be greater than zero")

        statement = (
            select(Transaction)
            .where(Transaction.owner_id == owner_id)
            .order_by(Transaction.created_at.desc(), Transaction.tx_id.desc())
            .limit(limit)
        )
        transactions = list(self._session.scalars(statement).all())
        self._log_query(
            action="repository.get_recent_transactions",
            inputs=(owner_id, limit),
            result_count=len(transactions),
        )
        return transactions

    def find_duplicate_transaction(
        self,
        source: Transaction,
        max_time_gap: timedelta = DEFAULT_DUPLICATE_WINDOW,
    ) -> Transaction | None:
        """Return the nearest transaction matching all duplicate criteria.

        A match must have a different transaction ID and the same owner,
        reference code, amount, and merchant within the inclusive time window.
        Transactions without a reference code can never be matched.
        """
        if max_time_gap < timedelta(0):
            raise ValueError("max_time_gap must not be negative")

        if source.reference_code is None:
            self._log_query(
                action="repository.find_duplicate_transaction",
                inputs=(source.tx_id, max_time_gap.total_seconds()),
                result_count=0,
            )
            return None

        statement = (
            select(Transaction)
            .where(
                Transaction.tx_id != source.tx_id,
                Transaction.owner_id == source.owner_id,
                Transaction.reference_code == source.reference_code,
                Transaction.amount == source.amount,
                Transaction.merchant_id == source.merchant_id,
                Transaction.created_at >= source.created_at - max_time_gap,
                Transaction.created_at <= source.created_at + max_time_gap,
            )
            .order_by(Transaction.created_at, Transaction.tx_id)
        )
        candidates = list(self._session.scalars(statement).all())
        duplicate = min(
            candidates,
            key=lambda transaction: (
                abs((transaction.created_at - source.created_at).total_seconds()),
                transaction.created_at,
                transaction.tx_id,
            ),
            default=None,
        )
        self._log_query(
            action="repository.find_duplicate_transaction",
            inputs=(source.tx_id, max_time_gap.total_seconds()),
            result_count=int(duplicate is not None),
        )
        return duplicate

    # ------------------------------------------------------------------ ghi
    #
    # v1 không có đường tạo giao dịch — mọi giao dịch đến từ seed. Các phương
    # thức dưới đây là đường ghi của lớp giao dịch v2. Chúng **không commit**:
    # bản ghi `transaction` và journal của nó phải nằm trong cùng một
    # transaction DB, và người gọi là người sở hữu transaction đó.

    def create_transaction(
        self,
        *,
        tx_id: str,
        owner_id: str,
        counterparty_id: str | None,
        status: TransactionStatus,
        amount: Decimal,
        merchant_id: str | None,
        reference_code: str | None,
        money_deducted: bool,
        created_at: datetime,
        is_simulated: bool = False,
    ) -> Transaction:
        """Ghi một bản ghi giao dịch mới vào session hiện tại."""
        transaction = Transaction(
            tx_id=tx_id,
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
        self._session.add(transaction)
        self._session.flush()
        self._log_query(
            action="repository.create_transaction",
            inputs=(tx_id, owner_id, str(amount)),
            result_count=1,
        )
        return transaction

    def get_wallet_account(self, customer_id: str) -> Account | None:
        """Ví cá nhân của một khách — nguồn và đích của giao dịch P2P.

        Khác `get_account_by_customer_id` ở chỗ loại trừ tài khoản merchant và
        tài khoản nghiệp vụ: tiền của khách chỉ nằm ở ví `personal`.
        """
        account = self._session.scalar(
            select(Account)
            .where(Account.customer_id == customer_id, Account.type == AccountType.PERSONAL)
            .order_by(Account.account_id)
            .limit(1)
        )
        self._log_query(
            action="repository.get_wallet_account",
            inputs=(customer_id,),
            result_count=int(account is not None),
        )
        return account

    def get_merchant_account(self, merchant_id: str) -> Account | None:
        """Tài khoản nhận tiền của một merchant."""
        account = self._session.scalar(
            select(Account).where(Account.account_id == merchant_id, Account.type == AccountType.MERCHANT)
        )
        self._log_query(
            action="repository.get_merchant_account",
            inputs=(merchant_id,),
            result_count=int(account is not None),
        )
        return account

"""Sổ cái bút toán kép: ghi journal, kiểm bất biến, đối soát.

Đặc tả: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md`. Quyết định nền: ADR-005.

Hai bất biến, và cách chúng được canh:

* **I1** — trong mỗi `journal_id`: `SUM(DEBIT) == SUM(CREDIT)`. Canh **lúc ghi**
  (`post_journal` từ chối journal lệch) và canh lại ở job đối soát.
* **I2** — với mọi tài khoản: `account.balance == SUM(CREDIT) - SUM(DEBIT)`.
  Canh ở job đối soát.

Vi phạm → **cảnh báo, không tự sửa.** Sổ tự chữa mình là cách làm mất dấu vết
của lỗi gốc: số dư trông đúng trở lại trong khi nguyên nhân vẫn còn đó.

`post_journal` **không commit**. Nó ghi vào session của người gọi để việc đặt
`status = EXECUTED` và việc ghi sổ nằm trong **cùng một transaction DB**. Tách
ra là mở cửa cho trạng thái "đã duyệt xong nhưng tiền chưa chuyển".
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from src.models.ledger import LedgerDirection, LedgerEntry
from src.models.transaction import Account, AccountStatus, AccountType
from src.services.logging_service import log_activity

logger = logging.getLogger(__name__)

#: Tài khoản nghiệp vụ — §4. Giữ tiền đã trừ khỏi ví khách nhưng chưa tới đích.
SUSPENSE_ACCOUNT_ID: Final = "acc_suspense"
#: Nguồn cuối khi merchant không đủ số dư đối ứng.
OPERATOR_ACCOUNT_ID: Final = "acc_operator"

#: Vế đối ứng của tiền được seed vào hệ. "Tiền chỉ vào hệ thống qua seed" là
#: một mệnh đề kiểm được chỉ khi lần vào đó cũng có bút toán: số dư âm của tài
#: khoản này đúng bằng tổng tiền đã phát hành. Không có nó thì I2 vỡ ngay ở
#: tài khoản đầu tiên được seed.
OPENING_ACCOUNT_ID: Final = "acc_opening"

SYSTEM_ACCOUNT_IDS: Final = frozenset({SUSPENSE_ACCOUNT_ID, OPERATOR_ACCOUNT_ID, OPENING_ACCOUNT_ID})

#: Ánh xạ `option` → nguồn tài trợ (§5). **Nằm trong lõi đóng, không cấu hình
#: qua UI ở v2.** Sai một dòng ở đây là tạo tiền — rủi ro khác hẳn về bậc so
#: với phân loại sai một khiếu nại.
FUNDING_SOURCE_BY_OPTION: Final[dict[str, str]] = {
    "rollback_ky_thuat": "suspense",
    "hoan_tien_giao_dich_trung": "merchant",
    "hoan_tien_dich_vu_loi": "merchant",
}


class LedgerError(ValueError):
    """Lỗi nghiệp vụ của sổ cái."""


class UnbalancedJournalError(LedgerError):
    """Journal không cân — vi phạm I1 ngay lúc ghi. Không bao giờ được lọt xuống DB."""


class LedgerAccountNotFoundError(LedgerError):
    """Bút toán trỏ tới tài khoản không tồn tại."""


class InsufficientFundingError(LedgerError):
    """Tài khoản tài trợ không đủ số dư.

    Mã lỗi ngoài API giữ nguyên `INSUFFICIENT_BALANCE_SOURCE` nhưng **đổi ý
    nghĩa**: nguồn tài trợ thiếu, không phải ví khách thiếu. Khách hết tiền vẫn
    phải được hoàn tiền.
    """


@dataclass(frozen=True)
class JournalLine:
    """Một vế của bút toán. `amount` luôn dương, hướng nằm ở `direction`."""

    account_id: str
    direction: LedgerDirection
    amount: Decimal


@dataclass(frozen=True)
class RefundPosting:
    """Kết quả ghi sổ một lần hoàn tiền."""

    journal_id: str
    funding_account_id: str
    amount: Decimal
    #: Journal ghi nhận khoản phải thu merchant, chỉ có khi merchant thiếu tiền.
    receivable_journal_id: str | None = None
    merchant_shortfall: bool = False


@dataclass(frozen=True)
class BalanceDiscrepancy:
    """Một tài khoản có `balance` lệch khỏi tổng ledger — vi phạm I2."""

    account_id: str
    cached_balance: Decimal
    ledger_balance: Decimal

    @property
    def difference(self) -> Decimal:
        return self.cached_balance - self.ledger_balance


@dataclass(frozen=True)
class ReconciliationReport:
    """Kết quả một lượt đối soát. `is_clean` là thứ duy nhất người gọi cần đọc."""

    checked_accounts: int
    checked_journals: int
    unbalanced_journals: tuple[str, ...] = ()
    balance_discrepancies: tuple[BalanceDiscrepancy, ...] = ()
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def is_clean(self) -> bool:
        return not self.unbalanced_journals and not self.balance_discrepancies

    @property
    def flagged_account_ids(self) -> tuple[str, ...]:
        """Tài khoản phải đưa vào danh sách chờ xử lý thủ công."""
        return tuple(item.account_id for item in self.balance_discrepancies)


def _as_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


# --------------------------------------------------------------------------
# Ghi sổ
# --------------------------------------------------------------------------


def post_journal(
    session: Session,
    lines: list[JournalLine],
    *,
    tx_id: str | None = None,
    proposal_id: str | None = None,
    created_at: datetime | None = None,
) -> str:
    """Ghi một journal cân bằng và cập nhật số dư cache. Trả `journal_id`.

    Không commit: người gọi sở hữu transaction. Đây là điều kiện để việc ghi sổ
    và việc đổi trạng thái nghiệp vụ không bao giờ tách rời nhau.
    """
    if len(lines) < 2:
        raise UnbalancedJournalError("Một chuyển động tiền cần tối thiểu hai bút toán đối ứng")

    debit = sum((_as_decimal(line.amount) for line in lines if line.direction is LedgerDirection.DEBIT), Decimal(0))
    credit = sum((_as_decimal(line.amount) for line in lines if line.direction is LedgerDirection.CREDIT), Decimal(0))
    if any(_as_decimal(line.amount) <= 0 for line in lines):
        raise UnbalancedJournalError("`amount` của bút toán phải dương; hướng nằm ở `direction`")
    if debit != credit:
        raise UnbalancedJournalError(f"Vi phạm I1: SUM(DEBIT)={debit} != SUM(CREDIT)={credit}")

    # Khóa theo thứ tự `account_id` tăng dần: hai journal chạm cùng cặp tài
    # khoản sẽ khóa cùng thứ tự nên không ôm nhau chờ. SQLite bỏ qua FOR UPDATE,
    # PostgreSQL thì không — và đây là chỗ cần nó.
    account_ids = sorted({line.account_id for line in lines})
    accounts = {
        account.account_id: account
        for account in session.scalars(
            select(Account).where(Account.account_id.in_(account_ids)).order_by(Account.account_id).with_for_update()
        ).all()
    }
    missing = [account_id for account_id in account_ids if account_id not in accounts]
    if missing:
        raise LedgerAccountNotFoundError(f"Không tìm thấy tài khoản: {', '.join(missing)}")

    journal_id = str(uuid.uuid4())
    timestamp = created_at or datetime.now(UTC)

    for line in lines:
        account = accounts[line.account_id]
        amount = _as_decimal(line.amount)
        delta = amount if line.direction is LedgerDirection.CREDIT else -amount
        account.balance = _as_decimal(account.balance) + delta
        session.add(
            LedgerEntry(
                entry_id=str(uuid.uuid4()),
                journal_id=journal_id,
                tx_id=tx_id,
                proposal_id=proposal_id,
                account_id=line.account_id,
                direction=line.direction,
                amount=amount,
                balance_after=account.balance,
                created_at=timestamp,
            )
        )

    session.flush()
    return journal_id


def post_transfer(
    session: Session,
    *,
    from_account_id: str,
    to_account_id: str,
    amount: Decimal | int,
    tx_id: str | None = None,
    proposal_id: str | None = None,
    created_at: datetime | None = None,
) -> str:
    """Chuyển tiền giữa hai tài khoản: đúng hai bút toán đối ứng."""
    if from_account_id == to_account_id:
        raise LedgerError("Nguồn và đích của một chuyển động phải khác nhau")
    value = _as_decimal(amount)
    return post_journal(
        session,
        [
            JournalLine(from_account_id, LedgerDirection.DEBIT, value),
            JournalLine(to_account_id, LedgerDirection.CREDIT, value),
        ],
        tx_id=tx_id,
        proposal_id=proposal_id,
        created_at=created_at,
    )


def resolve_funding_account_id(option: str, *, merchant_id: str | None) -> str:
    """Tra nguồn tài trợ theo bảng §5. Không có đường cấu hình, cố ý."""
    source = FUNDING_SOURCE_BY_OPTION.get(option)
    if source is None:
        raise LedgerError(f"`option` không có nguồn tài trợ: {option}")
    if source == "suspense":
        return SUSPENSE_ACCOUNT_ID
    if merchant_id is None:
        raise LedgerError(f"`option` {option} tài trợ từ merchant nhưng giao dịch không có `merchant_id`")
    return merchant_id


def post_refund(
    session: Session,
    *,
    option: str,
    amount: Decimal | int,
    destination_account_id: str,
    merchant_id: str | None = None,
    proposal_id: str | None = None,
    tx_id: str | None = None,
    created_at: datetime | None = None,
) -> RefundPosting:
    """Ghi sổ một lần hoàn tiền theo ánh xạ `option` → nguồn tài trợ (§5).

    Merchant không đủ số dư thì **vẫn hoàn tiền cho khách** — khách không liên
    quan tới việc merchant thiếu tiền. Lúc đó `acc_operator` đứng ra tài trợ và
    một journal thứ hai ghi nhận khoản phải thu merchant. Số dư merchant âm
    chính là khoản phải thu đó, và nó nổi lên ở báo cáo đối soát.
    """
    value = _as_decimal(amount)
    if value <= 0:
        raise LedgerError("Số tiền hoàn phải dương")

    destination = session.get(Account, destination_account_id)
    if destination is None:
        raise LedgerAccountNotFoundError(f"Không tìm thấy tài khoản đích: {destination_account_id}")
    if destination.type is AccountType.SYSTEM:
        raise LedgerError("Tài khoản nghiệp vụ không bao giờ là đích hoàn tiền")

    source_kind = FUNDING_SOURCE_BY_OPTION.get(option)
    if source_kind is None:
        # Nhãn `option` cũ từ v1 vẫn còn trong dữ liệu đang chạy. Rơi về nguồn
        # merchant như v1 thay vì chặn — bút toán kép mới là thứ chặn việc tạo
        # tiền, và nó vẫn cân dù nhãn có lạ. Nhưng phải kêu lên: một `option`
        # ngoài ba giá trị của ADR-005 §5 là dấu hiệu dữ liệu chưa được dọn.
        logger.warning("`option` ngoài bảng ánh xạ nguồn tài trợ: %s; rơi về nguồn merchant", option)
        source_kind = "merchant"

    if source_kind == "suspense":
        funding_account_id: str | None = SUSPENSE_ACCOUNT_ID
        funding = session.get(Account, SUSPENSE_ACCOUNT_ID)
        if funding is None:
            raise LedgerAccountNotFoundError(f"Không tìm thấy tài khoản tài trợ: {SUSPENSE_ACCOUNT_ID}")
        if _as_decimal(funding.balance) < value:
            # Tiền treo ở suspense là tiền đã trừ khỏi ví khách. Thiếu ở đây
            # nghĩa là sổ đã sai từ trước, không phải chuyện merchant chậm trả.
            raise InsufficientFundingError(
                f"INSUFFICIENT_BALANCE_SOURCE: {SUSPENSE_ACCOUNT_ID} còn {funding.balance}, cần {value}"
            )
        shortfall = False
    else:
        # Merchant không có tài khoản đối ứng cũng xử như merchant thiếu tiền:
        # cả hai đều là chuyện giữa ví và merchant, và khách không liên quan tới
        # chuyện đó. Chặn hoàn tiền ở đây là phạt nhầm người.
        funding_account_id = merchant_id
        funding = session.get(Account, merchant_id) if merchant_id else None
        shortfall = funding is None or _as_decimal(funding.balance) < value

    if not shortfall:
        assert funding_account_id is not None
        journal_id = post_transfer(
            session,
            from_account_id=funding_account_id,
            to_account_id=destination_account_id,
            amount=value,
            tx_id=tx_id,
            proposal_id=proposal_id,
            created_at=created_at,
        )
        return RefundPosting(journal_id=journal_id, funding_account_id=funding_account_id, amount=value)

    operator = session.get(Account, OPERATOR_ACCOUNT_ID)
    if operator is None:
        raise LedgerAccountNotFoundError(f"Không tìm thấy tài khoản tài trợ: {OPERATOR_ACCOUNT_ID}")
    if _as_decimal(operator.balance) < value:
        # `acc_operator` là nguồn cuối. Nó cạn nghĩa là hệ đã hết chỗ ứng, không
        # phải chuyện lùi một bước nữa được.
        raise InsufficientFundingError(
            f"INSUFFICIENT_BALANCE_SOURCE: {OPERATOR_ACCOUNT_ID} còn {operator.balance}, cần {value}"
        )

    journal_id = post_transfer(
        session,
        from_account_id=OPERATOR_ACCOUNT_ID,
        to_account_id=destination_account_id,
        amount=value,
        tx_id=tx_id,
        proposal_id=proposal_id,
        created_at=created_at,
    )
    receivable_journal_id = None
    if funding is not None and funding_account_id is not None:
        # Không có tài khoản merchant thì không có chỗ ghi nợ khoản phải thu.
        # Ghi một vế lẻ để "cho có" sẽ phá I1 ngay tại journal đó.
        receivable_journal_id = post_transfer(
            session,
            from_account_id=funding_account_id,
            to_account_id=OPERATOR_ACCOUNT_ID,
            amount=value,
            tx_id=tx_id,
            proposal_id=proposal_id,
            created_at=created_at,
        )
    logger.warning(
        "Merchant %s không đủ số dư đối ứng %s; acc_operator tài trợ (khoản phải thu: %s)",
        funding_account_id or "(không có tài khoản)",
        value,
        receivable_journal_id or "không ghi được",
    )
    log_activity(
        action="ledger_merchant_shortfall",
        actor="SYSTEM",
        db_session=session,
        output_summary=(
            f"merchant_id={funding_account_id or ''};amount={value};"
            f"funded_by={OPERATOR_ACCOUNT_ID};receivable_journal_id={receivable_journal_id}"
        ),
    )
    return RefundPosting(
        journal_id=journal_id,
        funding_account_id=OPERATOR_ACCOUNT_ID,
        amount=value,
        receivable_journal_id=receivable_journal_id,
        merchant_shortfall=True,
    )


def ensure_opening_balances(session: Session, *, created_at: datetime | None = None) -> list[str]:
    """Phát hành số dư seed thành bút toán. **Chỉ gọi từ đường seed.**

    Đây không phải cơ chế tự chữa sổ, và đừng dùng nó như vậy. Job đối soát
    thấy lệch thì cảnh báo rồi dừng; hàm này chạy ở chỗ khác hẳn — lúc dựng dữ
    liệu ban đầu, khi chưa có lịch sử nào để mà xóa mất.

    Chạy lại nhiều lần không sinh thêm bút toán: lần thứ hai `diff` đã bằng 0.
    """
    opening_account = session.get(Account, OPENING_ACCOUNT_ID)
    if opening_account is None:
        opening_account = Account(
            account_id=OPENING_ACCOUNT_ID,
            customer_id=None,
            type=AccountType.SYSTEM,
            balance=Decimal(0),
            status=AccountStatus.ACTIVE,
        )
        session.add(opening_account)
        session.flush()

    journal_ids: list[str] = []
    accounts = session.scalars(
        select(Account).where(Account.account_id != OPENING_ACCOUNT_ID).order_by(Account.account_id)
    ).all()
    for account in accounts:
        difference = _as_decimal(account.balance) - ledger_balance(session, account.account_id)
        if difference == 0:
            continue
        # `post_transfer` tự cập nhật cache số dư, nên trả `balance` về mốc
        # trước khi ghi để bút toán không cộng chồng lên chính con số đang cần khớp.
        account.balance = _as_decimal(account.balance) - difference
        session.flush()
        if difference > 0:
            journal_ids.append(
                post_transfer(
                    session,
                    from_account_id=OPENING_ACCOUNT_ID,
                    to_account_id=account.account_id,
                    amount=difference,
                    created_at=created_at,
                )
            )
        else:
            journal_ids.append(
                post_transfer(
                    session,
                    from_account_id=account.account_id,
                    to_account_id=OPENING_ACCOUNT_ID,
                    amount=-difference,
                    created_at=created_at,
                )
            )
    return journal_ids


# --------------------------------------------------------------------------
# Truy vấn
# --------------------------------------------------------------------------


def ledger_balance(session: Session, account_id: str) -> Decimal:
    """Số dư suy ra từ sổ — nguồn sự thật. `account.balance` chỉ là cache."""
    credit = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.account_id == account_id,
            LedgerEntry.direction == LedgerDirection.CREDIT,
        )
    )
    debit = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.account_id == account_id,
            LedgerEntry.direction == LedgerDirection.DEBIT,
        )
    )
    return _as_decimal(credit or 0) - _as_decimal(debit or 0)


def journal_entries(session: Session, journal_id: str) -> list[LedgerEntry]:
    """Các bút toán của một journal, theo thứ tự ghi."""
    return list(
        session.scalars(
            select(LedgerEntry).where(LedgerEntry.journal_id == journal_id).order_by(LedgerEntry.created_at)
        ).all()
    )


def has_refund_journal(session: Session, tx_id: str) -> bool:
    """Giao dịch gốc đã từng được hoàn chưa — precondition #3 kiểm bằng sổ.

    v1 chỉ dựa vào `idempotency_key`, tức là không kiểm được thật: khóa mất đi
    khi tiến trình khởi động lại, còn sổ thì không.
    """
    from src.models.return_request import ReturnRequest

    if session.scalar(select(ReturnRequest.journal_id).where(ReturnRequest.tx_id == tx_id)):
        return True
    return (
        session.scalar(
            select(func.count())
            .select_from(LedgerEntry)
            .where(LedgerEntry.tx_id == tx_id, LedgerEntry.proposal_id.is_not(None))
        )
        or 0
    ) > 0


# --------------------------------------------------------------------------
# Đối soát — I1 và I2
# --------------------------------------------------------------------------


def find_unbalanced_journals(session: Session) -> list[str]:
    """I1: journal nào có `SUM(DEBIT) != SUM(CREDIT)`.

    Cộng có dấu rồi lọc khác 0 — làm trong SQL để job đối soát không phải kéo
    toàn bộ sổ về bộ nhớ mỗi chu kỳ.
    """
    signed_total = func.sum(
        case(
            (LedgerEntry.direction == LedgerDirection.CREDIT, LedgerEntry.amount),
            else_=-LedgerEntry.amount,
        )
    )
    rows = session.execute(
        select(LedgerEntry.journal_id).group_by(LedgerEntry.journal_id).having(signed_total != 0)
    ).all()
    return sorted(str(row[0]) for row in rows)


def find_balance_discrepancies(session: Session) -> list[BalanceDiscrepancy]:
    """I2: tài khoản nào có `balance` lệch khỏi tổng ledger."""
    discrepancies: list[BalanceDiscrepancy] = []
    for account in session.scalars(select(Account).order_by(Account.account_id)).all():
        derived = ledger_balance(session, account.account_id)
        cached = _as_decimal(account.balance)
        if cached != derived:
            discrepancies.append(
                BalanceDiscrepancy(
                    account_id=account.account_id,
                    cached_balance=cached,
                    ledger_balance=derived,
                )
            )
    return discrepancies


def reconcile(session: Session) -> ReconciliationReport:
    """Chạy I1 và I2 cho toàn hệ, ghi log, **không tự sửa gì**."""
    unbalanced = find_unbalanced_journals(session)
    discrepancies = find_balance_discrepancies(session)
    journal_count = (
        session.scalar(select(func.count(func.distinct(LedgerEntry.journal_id))).select_from(LedgerEntry)) or 0
    )
    account_count = session.scalar(select(func.count()).select_from(Account)) or 0

    report = ReconciliationReport(
        checked_accounts=int(account_count),
        checked_journals=int(journal_count),
        unbalanced_journals=tuple(unbalanced),
        balance_discrepancies=tuple(discrepancies),
    )

    summary = (
        f"accounts={report.checked_accounts};journals={report.checked_journals};"
        f"unbalanced_journals={len(report.unbalanced_journals)};"
        f"balance_discrepancies={len(report.balance_discrepancies)}"
    )
    log_activity(action="ledger_reconcile", actor="SYSTEM", output_summary=summary)

    if not report.is_clean:
        # Cảnh báo và dừng ở đó. Tự đồng bộ `balance` về khớp ledger sẽ xóa mất
        # bằng chứng của lỗi gốc — và lỗi gốc mới là thứ phải sửa.
        logger.error(
            "Đối soát sổ cái phát hiện lệch: %s | tài khoản chờ xử lý thủ công: %s",
            summary,
            ", ".join(report.flagged_account_ids) or "(không có)",
        )
    return report


def reconcile_with_session(session_factory: Any) -> ReconciliationReport:
    """Chạy đối soát trên một session mới. Dùng cho job nền."""
    with session_factory() as session:
        return reconcile(session)

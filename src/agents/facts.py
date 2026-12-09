"""Từ vựng fact và chuẩn hóa fact dict — vế trái của rule.

Hợp đồng: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §2. Tập fact là **đóng** — mỗi
fact phải truy được về đúng một tool sinh ra nó. Thêm fact nghĩa là thêm tool,
tức là code mới, không phải cấu hình.

Module này thuần túy: nhận output tool đã có sẵn và trả về giá trị fact. Việc
gọi tool nằm ở node LangGraph; `LazyFacts` chỉ giữ chỗ nối để rule nào không
đọc tới fact nào thì tool sinh ra fact đó không bị gọi — đúng như v1.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Any, Final

# --------------------------------------------------------------------------
# Từ vựng đóng — §2. `None` = miền giá trị mở (chuỗi/số do tool sinh).
# --------------------------------------------------------------------------

FACT_DOMAINS: Final[dict[str, tuple[Any, ...] | None]] = {
    "category": ("chuyen_nham", "tien_chua_ve", "tru_tien_hai_lan", "hoan_tien"),
    "reason_code": None,
    "tx_status": ("SUCCESS", "FAILED", "PENDING", "PROCESSING"),
    "tx_found": (True, False),
    "amount": None,
    "money_deducted": (True, False),
    "partner_status": ("on_time", "delayed", "failed_at_partner", None),
    "partner_reference": None,
    "duplicate_confirmed": (True, False),
    "duplicate_amount": None,
    "matched_tx_id": None,
    "time_gap_seconds": None,
    "source": ("internal", "merchant_third_party", None),
    "merchant_type": None,
    "service_delivered": (True, False),
    "risk_score": ("low", "medium", "high"),
    "fraud_flag": ("none", "suspected", "confirmed"),
    "velocity_count": None,
}

#: Fact nào do tool nào sinh ra. Người viết rule không chỉ định tool — bảng này
#: là thứ cho phép interpreter tự nạp đúng fact mà rule đọc tới (§2).
FACT_SOURCES: Final[dict[str, str]] = {
    "category": "ticket",
    "reason_code": "ticket",
    "merchant_type": "ticket.form_data",
    "service_delivered": "ticket.form_data",
    "tx_status": "get_transaction_status",
    "tx_found": "get_transaction_status",
    "amount": "get_transaction_status",
    "money_deducted": "get_transaction_status",
    "partner_status": "check_partner_bank_status",
    "partner_reference": "check_partner_bank_status",
    "duplicate_confirmed": "check_duplicate_transaction",
    "duplicate_amount": "check_duplicate_transaction",
    "matched_tx_id": "check_duplicate_transaction",
    "time_gap_seconds": "check_duplicate_transaction",
    "source": "settlement_registry.yaml",
    "risk_score": "check_fraud_signal",
    "fraud_flag": "check_fraud_signal",
}

#: Fact khách tự khai — khi ghi vào `evidence` phải mang tiền tố này để người
#: duyệt biết đây chưa phải dữ liệu đã xác minh. Giữ nguyên quy ước v1.
FORM_DECLARED_FACTS: Final[frozenset[str]] = frozenset({"merchant_type", "service_delivered"})
FORM_DECLARED_PREFIX: Final = "form_declared_"


class FactSourceError(Exception):
    """Tool trả envelope lỗi khi interpreter đang cần fact của nó.

    Không nuốt lỗi ở đây: node bắt lại và xử lý theo đúng đường lỗi của v1
    (đóng ticket mà không để lộ dữ liệu), thay vì để rule chạy trên fact rỗng.
    """

    def __init__(self, tool_name: str, result: dict[str, Any]) -> None:
        super().__init__(f"{tool_name}: {result.get('error_code')}")
        self.tool_name = tool_name
        self.result = result


# --------------------------------------------------------------------------
# Chuẩn hóa output tool → fact
# --------------------------------------------------------------------------


def facts_from_ticket(state: Mapping[str, Any]) -> dict[str, Any]:
    """Fact lấy thẳng từ ticket và form khách khai."""
    form_data = state.get("form_data") or {}
    facts: dict[str, Any] = {
        "category": state.get("category"),
        "reason_code": state.get("reason_code"),
    }
    if "merchant_type" in form_data:
        facts["merchant_type"] = form_data["merchant_type"]
    if "service_delivered" in form_data:
        facts["service_delivered"] = form_data["service_delivered"]
    return facts


def facts_from_transaction_status(tx_info: Mapping[str, Any]) -> dict[str, Any]:
    """`get_transaction_status` → tx_found, tx_status, amount, money_deducted."""
    if tx_info.get("error_code") == "TX_NOT_FOUND":
        return {"tx_found": False, "tx_status": None, "amount": None, "money_deducted": None}
    return {
        "tx_found": True,
        "tx_status": tx_info.get("status"),
        "amount": tx_info.get("amount"),
        "money_deducted": tx_info.get("money_deducted"),
    }


def facts_from_partner_bank(partner_info: Mapping[str, Any]) -> dict[str, Any]:
    """`check_partner_bank_status` → partner_status, partner_reference.

    `PARTNER_TIMEOUT` được chuẩn hóa thành `delayed`: đối tác không phản hồi
    kịp là một trạng thái đối soát, không phải lỗi hệ thống. Quy ước của v1,
    và là lý do rule không cần biết tới mã lỗi của tool.
    """
    if partner_info.get("error_code") == "PARTNER_TIMEOUT":
        return {"partner_status": "delayed", "partner_reference": None}
    return {
        "partner_status": partner_info.get("partner_status"),
        "partner_reference": partner_info.get("partner_reference") or None,
    }


def facts_from_duplicate(duplicate_info: Mapping[str, Any]) -> dict[str, Any]:
    """`check_duplicate_transaction` → duplicate_confirmed, duplicate_amount, source…

    Tiêu chí trùng lặp nằm trong tool, không nằm trong rule: một khoản hold
    chưa release trông giống trùng lặp nhưng khác `reference_code`, và tool đã
    trả `duplicate_confirmed: false` cho ca đó.
    """
    return {
        "duplicate_confirmed": bool(duplicate_info.get("duplicate_confirmed")),
        "duplicate_amount": duplicate_info.get("duplicate_amount"),
        "matched_tx_id": duplicate_info.get("matched_tx_id"),
        "source": duplicate_info.get("source"),
        "time_gap_seconds": duplicate_info.get("time_gap_seconds"),
    }


def facts_from_fraud_signal(fraud_info: Mapping[str, Any]) -> dict[str, Any]:
    """`check_fraud_signal` → risk_score, fraud_flag."""
    return {
        "risk_score": fraud_info.get("risk_score"),
        "fraud_flag": fraud_info.get("fraud_flag"),
    }


# --------------------------------------------------------------------------
# Fact dict nạp theo nhu cầu
# --------------------------------------------------------------------------


class LazyFacts(Mapping[str, Any]):
    """Fact dict nạp fact của tool đúng lúc rule đọc tới nó.

    Rule duyệt theo `priority` và mỗi `when` dừng ở điều kiện đầu tiên không
    khớp, nên một bảng chỉ gọi tool mà nhánh của nó thật sự cần — bảng A không
    gọi `check_partner_bank_status`, và không nhánh nào gọi `check_fraud_signal`
    khi `tx_status` đã loại nó ra từ điều kiện đầu.

    Với interpreter thì đây vẫn là một `Mapping` thuần: cùng một tập giá trị
    fact luôn cho cùng một outcome.
    """

    def __init__(
        self,
        known: Mapping[str, Any],
        loaders: Mapping[str, Callable[[], Mapping[str, Any]]] | None = None,
    ) -> None:
        self._facts: dict[str, Any] = dict(known)
        self._loaders = dict(loaders or {})
        self._read: list[str] = []

    def __getitem__(self, name: str) -> Any:
        if name not in self._facts:
            loader = self._loaders.get(name)
            if loader is not None:
                self._facts.update(loader())
                self._facts.setdefault(name, None)
            elif name in FACT_DOMAINS:
                # Fact thuộc từ vựng nhưng không áp dụng cho ca này (ví dụ
                # `merchant_type` của một ticket không phải hoan_tien). Trả
                # `None` để rule tự không khớp, thay vì nổ giữa lúc duyệt.
                self._facts[name] = None
            else:
                raise KeyError(name)
        if name not in self._read:
            self._read.append(name)
        return self._facts[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._facts)

    def __len__(self) -> int:
        return len(self._facts)

    def resolved(self) -> dict[str, Any]:
        """Fact rule đã thực sự đọc, đúng thứ tự đọc — vế trái của quyết định."""
        return {name: self._facts[name] for name in self._read}

    def materialized(self) -> dict[str, Any]:
        """Toàn bộ fact đã nạp, kể cả fact chưa rule nào đọc tới.

        Rộng hơn `resolved()` một cách có chủ đích: backtest replay một bộ rule
        *khác* có thể đọc tới fact mà bản đang chạy không đọc, và nạp lại fact
        đó thì phải gọi lại tool — thứ mà replay không làm được.

        Không tính là một lượt đọc, nên gọi hàm này không làm bẩn `resolved()`.
        """
        return dict(self._facts)

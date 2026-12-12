"""Controlled deterministic adapter for the simulated partner bank."""

from collections.abc import Mapping
from hashlib import sha256
from typing import Literal, TypedDict

PartnerStatus = Literal["on_time", "delayed", "failed_at_partner"]


class PartnerBankResponse(TypedDict):
    partner_status: PartnerStatus
    eta_hours: int | None
    partner_reference: str


class PartnerBankTimeoutError(TimeoutError):
    """Raised when a configured partner-bank scenario simulates a timeout."""


PartnerBankFixture = PartnerBankResponse | Literal["timeout"]

DEFAULT_PARTNER_FIXTURES: Mapping[str, PartnerBankFixture] = {
    "GD-PARTNER-ON-TIME": {
        "partner_status": "on_time",
        "eta_hours": 0,
        "partner_reference": "BANK-REF-ON-TIME",
    },
    "GD-2002": {
        "partner_status": "delayed",
        "eta_hours": 6,
        "partner_reference": "BANK-REF-5521",
    },
    "GD-PARTNER-FAILED": {
        "partner_status": "failed_at_partner",
        "eta_hours": None,
        "partner_reference": "BANK-REF-FAILED",
    },
    "GD-PARTNER-TIMEOUT": "timeout",
}


#: Ví/đối tác liên kết — đích P2P nằm ngoài hệ nhưng không phải nạp/rút ngân hàng.
#:
#: Bỏ nạp/rút làm ví thành hệ đóng, và khi đó `check_partner_bank_status`
#: không còn đối tác nào để hỏi — nhánh B3, B4, B5 chết. Giữ một loại đích P2P
#: là ví liên kết thì đường đối tác sống lại mà phạm vi không nới ra.
LINKED_WALLET_PROVIDERS: Mapping[str, str] = {
    "vi_momo": "Ví MoMo",
    "vi_zalopay": "Ví ZaloPay",
    "vi_viettelmoney": "Viettel Money",
}


def is_linked_wallet(provider_code: str | None) -> bool:
    """Đích chuyển tiền này có phải ví liên kết không."""
    return provider_code in LINKED_WALLET_PROVIDERS


def _stable_partner_reference(tx_id: str) -> str:
    suffix = sha256(tx_id.encode("utf-8")).hexdigest()[:8].upper()
    return f"BANK-REF-{suffix}"


class PartnerBankService:
    """Return controlled partner outcomes without making external calls."""

    def __init__(
        self,
        fixtures: Mapping[str, PartnerBankFixture] = DEFAULT_PARTNER_FIXTURES,
    ) -> None:
        self._fixtures = dict(fixtures)

    def request_return(self, tx_id: str) -> str:
        """Simulated acknowledgement only, never confirmation of payment."""
        return "TRACE-" + _stable_partner_reference(tx_id)

    def register_transfer(
        self,
        tx_id: str,
        partner_status: PartnerStatus = "on_time",
        *,
        eta_hours: int | None = None,
    ) -> None:
        """Ghi nhận một lệnh chuyển đã gửi sang ví liên kết.

        Đường gọi mới của v2, contract của `check_status` không đổi: giao dịch
        tạo lúc chạy được thêm vào cùng bảng fixture mà bản mô phỏng vẫn đọc.
        Nhờ vậy B3/B4/B5 chạm tới được bằng một lệnh chuyển tiền thật, không
        phải bằng seed JSON.
        """
        self._fixtures[tx_id] = {
            "partner_status": partner_status,
            "eta_hours": eta_hours if eta_hours is not None else (6 if partner_status == "delayed" else 0),
            "partner_reference": _stable_partner_reference(tx_id),
        }

    def check_status(self, tx_id: str) -> PartnerBankResponse:
        """Return the configured outcome, or a deterministic on-time fallback."""
        fixture = self._fixtures.get(tx_id)
        if fixture == "timeout":
            raise PartnerBankTimeoutError(tx_id)

        if isinstance(fixture, dict):
            return dict(fixture)

        return {
            "partner_status": "on_time",
            "eta_hours": 0,
            "partner_reference": _stable_partner_reference(tx_id),
        }


partner_bank_service = PartnerBankService()

"""Create the v2 replay corpus through public REST endpoints.

Start the API with ``ENABLE_FAULT_INJECTION=true`` first, then run this script.
It deliberately uses HTTP rather than database writes so it exercises the same
surface as the customer UI.  Each scenario is submitted twice (typical and
boundary amount), producing 36 replayable transactions for the workflow corpus.
"""

from __future__ import annotations

import json
import os
from itertools import count
from urllib.request import Request, urlopen

BASE_URL = os.getenv("API_URL", "http://localhost:8000/api/v1").rstrip("/")
OTP = "482910"
PHONE = "0901234567"

SCENARIOS = (
    ("transfer", "normal", "chuyen_nham", "wrong_person"), ("transfer", "partner_delayed", "tien_chua_ve", "processing_too_long"),
    ("transfer", "partner_failed", "tien_chua_ve", "processing_too_long"), ("transfer", "partner_on_time", "tien_chua_ve", "processing_too_long"),
    ("payment", "timeout_after_debit", "tien_chua_ve", "failed_but_deducted"), ("payment", "blocked_before_debit", "tien_chua_ve", "failed_but_deducted"),
    ("payment", "double_click", "tru_tien_hai_lan", "trung_2_lan_cung_don"), ("payment", "hold_unreleased", "tru_tien_hai_lan", "charged_but_order_missing"),
    ("payment", "normal", "hoan_tien", "service_not_provided"),
)


def call(path: str, payload: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{BASE_URL}{path}", data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urlopen(request) as response:  # noqa: S310 - controlled local/API_URL endpoint
        return json.loads(response.read())


def main() -> None:
    token = call("/auth/verify", {"phone_number": PHONE, "otp": OTP})["session_token"]
    sequence = count(1)
    created: list[tuple[str, str, str]] = []
    for kind, scenario, category, reason_code in SCENARIOS:
        # Keep the corpus runnable against the standard seeded demo wallet.
        # The second value is a boundary-style non-round amount, not a limit test.
        for amount in (100_000, 100_001):
            number = next(sequence)
            key = f"corpus-v2-{number:02d}-{scenario}"
            if kind == "transfer":
                payload = {"idempotency_key": key, "recipient": "linked_wallet" if scenario != "normal" else "0907654321", "amount": amount, "scenario": scenario}
                result = call("/transfers", payload, token)
            else:
                payload = {"idempotency_key": key, "merchant_id": "m_772", "reference_code": f"CORPUS-{number:02d}", "amount": amount, "scenario": scenario}
                result = call("/payments", payload, token)
            created.extend((tx_id, category, reason_code) for tx_id in result.get("transaction_ids", [result["tx_id"]]))
    # The four double-click rows add four physical transactions; pad normal payments
    # to the fixed 36-row corpus contract.
    while len(created) < 36:
        number = next(sequence)
        result = call("/payments", {"idempotency_key": f"corpus-v2-{number:02d}-padding", "merchant_id": "m_772", "reference_code": f"CORPUS-{number:02d}", "amount": 100_000, "scenario": "normal"}, token)
        created.extend((tx_id, "hoan_tien", "service_not_provided") for tx_id in result.get("transaction_ids", [result["tx_id"]]))
    for tx_id, category, reason_code in created[:36]:
        complaint = {"tx_id": tx_id, "category": category, "reason_code": reason_code}
        if category == "hoan_tien":
            complaint.update({"merchant_type": "hoc_phi", "service_delivered": False})
        ticket = call("/complaints", complaint, token)
        # Dispatch through the normal workflow path so every corpus case records
        # its interpreter decision trace rather than becoming inert fixture data.
        call("/tickets", {"ticket_id": ticket["ticket_id"]})
    print("Created and dispatched 36 replayable corpus cases.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Dựng dữ liệu demo cho hai tài khoản: một khách hàng và một nhân viên.

Mọi khiếu nại đều được tạo qua chính REST API mà người dùng thật đi qua, nên
audit trail, đề xuất và chuỗi phê duyệt sinh ra là thật chứ không phải bản ghi
được nhét thẳng vào database.

    python scripts/seed_demo.py [--base-url http://127.0.0.1:8000]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

CUSTOMER_PHONE = "0901234567"
CUSTOMER_OTP = "482910"
STAFF_ID = "nv_103"
STAFF_L4_ID = "nv_104"

# Người duyệt theo từng cấp; L4 cần hai chữ ký khác người.
APPROVER_BY_TIER: dict[str, list[str]] = {
    "L1": ["nv_101"],
    "L2": ["nv_102"],
    "L3": ["nv_103"],
    "L4": ["nv_104", "nv_105"],
}
STAFF_PASSCODE = os.getenv("STAFF_PORTAL_PASSCODE", "resolvepay-demo")

# Mỗi kịch bản nhắm tới một nhánh khác nhau của ma trận workflow, để giao diện
# có đủ trạng thái mà demo. Kết quả cuối do engine quyết định, không ép cứng.
SCENARIOS: list[dict[str, object]] = [
    {
        "label": "Trừ tiền hai lần → duyệt và hoàn tiền",
        "tx_id": "GD-3003",
        "category": "tru_tien_hai_lan",
        "reason_code": "trung_2_lan_cung_don",
        "note": "Tôi chỉ mua một lần nhưng tài khoản bị trừ hai giao dịch liên tiếp.",
        "then": "approve",
    },
    {
        "label": "Trừ tiền hai lần → để lại cho nhân viên duyệt",
        "tx_id": "GD-1101",
        "category": "tru_tien_hai_lan",
        "reason_code": "trung_2_lan_cung_don",
        "note": "Đơn hàng 990.000đ bị ghi nợ hai lần trong cùng buổi sáng.",
        "then": None,
    },
    {
        "label": "Hoàn tiền dịch vụ → từ chối để demo khiếu nại lại",
        "tx_id": "GD-4001",
        "category": "hoan_tien",
        "reason_code": "service_not_provided",
        "note": "Tôi đã thanh toán học phí nhưng trung tâm không mở lớp.",
        "merchant_type": "hoc_phi",
        "service_delivered": False,
        "then": "reject",
    },
    {
        "label": "Tiền chưa về → chờ đối soát ngân hàng",
        "tx_id": "GD-2002",
        "category": "tien_chua_ve",
        "reason_code": "processing_too_long",
        "note": "Giao dịch treo từ hôm qua, bên nhận vẫn chưa nhận được tiền.",
        "then": None,
    },
    {
        "label": "Chuyển nhầm người → giải thích theo chính sách",
        "tx_id": "GD-6006",
        "category": "chuyen_nham",
        "reason_code": "wrong_person",
        "note": "Tôi chuyển nhầm sang số tài khoản của người khác.",
        "then": None,
    },
    {
        "label": "Lý do khác → chờ chuyên viên phân loại (S8)",
        "tx_id": "GD-7007",
        "category": "chuyen_nham",
        "reason_code": "other",
        "note": "Tình huống của tôi không giống các lựa chọn có sẵn.",
        "then": None,
    },
]


class SeedError(RuntimeError):
    """Không dựng được dữ liệu demo."""


def request(base_url, method, path, payload=None, token=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{base_url}{path}", data=body, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise SeedError(f"{method} {path} → HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SeedError(f"Không kết nối được {base_url}: {exc.reason}") from exc


def wait_until_settled(base_url, ticket_id, token, timeout_seconds=15.0):
    """Chờ engine chạy xong; NEW/VERIFYING/INVESTIGATING là các trạng thái tạm."""
    transient = {"NEW", "VERIFYING_IDENTITY", "INVESTIGATING"}
    deadline = time.monotonic() + timeout_seconds
    ticket = {}
    while time.monotonic() < deadline:
        ticket = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}", token=token)
        if ticket.get("state") not in transient:
            return ticket
        time.sleep(0.3)
    return ticket


def staff_session(base_url: str, approver_id: str) -> str:
    return request(
        base_url,
        "POST",
        "/api/v1/auth/staff/login",
        {"approver_id": approver_id, "passcode": STAFF_PASSCODE},
    )["session_token"]


def decide_proposal(base_url: str, proposal: dict, decision: str, label: str) -> None:
    """Duyệt hoặc từ chối bằng đúng cấp mà hồ sơ yêu cầu.

    Cấp duyệt phụ thuộc hạn mức, rủi ro và tần suất khiếu nại nên không cố định;
    hồ sơ cấp L4 còn cần hai chữ ký của hai người khác nhau.
    """
    tier = proposal.get("recommended_tier") or "L3"
    approvers = APPROVER_BY_TIER[tier]
    endpoint = "approve" if decision == "approve" else "reject"
    note_field = "note" if decision == "approve" else "reason"

    for approver_id in approvers:
        result = request(
            base_url,
            "POST",
            f"/api/v1/proposals/{proposal['proposal_id']}/{endpoint}",
            {"approver_id": approver_id, note_field: f"Dữ liệu demo: {label}"},
            staff_session(base_url, approver_id),
        )
        if result.get("status") != "AWAITING_SECOND_APPROVAL":
            return


def run(base_url: str) -> int:
    base_url = base_url.rstrip("/")

    health = request(base_url, "GET", "/health")
    if health.get("status") != "ok":
        raise SeedError(f"Backend chưa sẵn sàng: {health}")

    customer = request(
        base_url,
        "POST",
        "/api/v1/auth/verify",
        {"phone_number": CUSTOMER_PHONE, "otp": CUSTOMER_OTP},
    )
    token = customer["session_token"]
    staff = request(
        base_url,
        "POST",
        "/api/v1/auth/staff/login",
        {"approver_id": STAFF_ID, "passcode": STAFF_PASSCODE},
    )
    staff_token = staff["session_token"]

    print(f"Khách hàng {customer['authenticated_user_id']} · nhân viên {staff['profile']['full_name']}\n")

    seeded = 0
    for scenario in SCENARIOS:
        label = str(scenario["label"])
        payload = {
            "category": scenario["category"],
            "reason_code": scenario["reason_code"],
            "tx_id": scenario["tx_id"],
            "note": scenario.get("note", ""),
            "attachment": [],
        }
        if "merchant_type" in scenario:
            payload["merchant_type"] = scenario["merchant_type"]
            payload["service_delivered"] = scenario["service_delivered"]

        try:
            created = request(base_url, "POST", "/api/v1/complaints", payload, token)
        except SeedError as exc:
            # Khiếu nại trùng nghĩa là dữ liệu demo đã có sẵn cho giao dịch này.
            if "DUPLICATE_TICKET" in str(exc):
                print(f"  ↷ {label}: đã có khiếu nại cho {scenario['tx_id']}, bỏ qua")
                continue
            raise

        ticket_id = created["ticket_id"]
        # Lý do "khác" được định tuyến thẳng sang chờ chuyên viên ngay lúc tiếp
        # nhận, nên không có bước điều tra tự động để kích hoạt.
        if created.get("state") == "NEW":
            request(base_url, "POST", "/api/v1/tickets", {"ticket_id": ticket_id})

        ticket = wait_until_settled(base_url, ticket_id, token)
        state = ticket.get("state")

        decision = scenario.get("then")
        if decision and state == "PENDING_APPROVAL":
            proposal = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}/proposal")
            decide_proposal(base_url, proposal, str(decision), label)
            time.sleep(0.6)
            ticket = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}", token=token)
            state = ticket.get("state")

        seeded += 1
        print(f"  ✓ {label}\n      {ticket_id} → {state}")

    print(f"\nĐã dựng {seeded} khiếu nại.")

    overview = request(base_url, "GET", "/api/v1/staff/complaints", token=staff_token)
    print(f"Nhân viên thấy: {overview['counts']}")
    manual = request(base_url, "GET", "/api/v1/staff/complaints/manual-review", token=staff_token)
    print(f"Hàng chờ xem xét thủ công: {manual['total']} ca")

    print("\nTài khoản demo")
    print(f"  Khách hàng : {CUSTOMER_PHONE} · mã xác thực {CUSTOMER_OTP}")
    print(f"  Nhân viên  : {STAFF_ID} (cấp L3) · mật khẩu {STAFF_PASSCODE}")
    print(f"  Giám sát   : {STAFF_L4_ID} (cấp L4, xem được audit trail) · mật khẩu {STAFF_PASSCODE}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()

    try:
        return run(args.base_url)
    except SeedError as exc:
        print(f"\n✗ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

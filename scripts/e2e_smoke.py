#!/usr/bin/env python3
"""Kiểm tra toàn tuyến trên một API đang chạy thật.

Chạy đúng những gì người dùng làm: khách xác thực, chọn giao dịch, gửi khiếu
nại, engine điều tra, nhân viên đăng nhập và phê duyệt, rồi tra audit trail.
Không mock, không import code ứng dụng — chỉ gọi HTTP như client thật.

    python scripts/e2e_smoke.py [--base-url http://127.0.0.1:8000]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEMO_OTP = "482910"
DEMO_PHONE = "0901234567"
DEMO_TX = "GD-3003"
STAFF_PASSCODE = os.getenv("STAFF_PORTAL_PASSCODE", "resolvepay-demo")
AUDIT_STAFF_ID = "nv_104"

# Cấp duyệt của một hồ sơ không cố định: quy tắc tần suất khiếu nại có thể nâng
# cấp so với mức tính theo hạn mức. Chọn người duyệt theo đúng cấp mà API trả về
# thay vì giả định, để bài kiểm tra vẫn đúng khi dữ liệu thay đổi.
APPROVER_BY_TIER = {"L1": "nv_101", "L2": "nv_102", "L3": "nv_103", "L4": "nv_104"}

# Người duyệt L4 thứ hai, phục vụ quy tắc duyệt kép ở cấp cao nhất.
SECOND_L4_ID = "nv_105"


class SmokeError(AssertionError):
    """Một bước trong luồng không đạt kỳ vọng."""


def request(
    base_url: str,
    method: str,
    path: str,
    payload: dict | None = None,
    token: str | None = None,
) -> dict:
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
        raise SmokeError(f"{method} {path} → HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SmokeError(f"{method} {path} → không kết nối được: {exc.reason}") from exc


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def step(name: str) -> None:
    print(f"  → {name}", flush=True)


def wait_for_state(
    base_url: str,
    ticket_id: str,
    token: str,
    target: set[str],
    timeout_seconds: float = 20.0,
) -> dict:
    """Engine chạy nền, nên trạng thái được chờ theo mốc thời gian thật."""
    deadline = time.monotonic() + timeout_seconds
    ticket: dict = {}
    while time.monotonic() < deadline:
        ticket = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}", token=token)
        if ticket.get("state") in target:
            return ticket
        time.sleep(0.4)
    raise SmokeError(
        f"Ticket {ticket_id} không đạt trạng thái {sorted(target)} sau {timeout_seconds}s; "
        f"trạng thái cuối là {ticket.get('state')!r}"
    )


def run(base_url: str) -> None:
    base_url = base_url.rstrip("/")

    step("health check")
    health = request(base_url, "GET", "/health")
    check(health.get("status") == "ok", f"health không ok: {health}")
    check(health.get("database") == "ready", f"database chưa sẵn sàng: {health}")

    step("khách hàng xác thực OTP")
    auth = request(base_url, "POST", "/api/v1/auth/verify", {"phone_number": DEMO_PHONE, "otp": DEMO_OTP})
    customer_token = auth["session_token"]
    customer_id = auth["authenticated_user_id"]
    check(bool(customer_token), "không nhận được session token")

    step("OTP sai bị từ chối")
    try:
        request(base_url, "POST", "/api/v1/auth/verify", {"phone_number": DEMO_PHONE, "otp": "000000"})
        raise SmokeError("OTP sai lẽ ra phải bị từ chối")
    except SmokeError as exc:
        check("401" in str(exc), f"OTP sai phải trả 401, nhận: {exc}")

    step("nạp giao dịch gần đây")
    account_id = f"acc_{customer_id.removeprefix('cus_')}"
    transactions = request(
        base_url,
        "GET",
        f"/api/v1/accounts/{account_id}/recent-transactions",
        token=customer_token,
    )["transactions"]
    check(len(transactions) > 0, "danh sách giao dịch rỗng")
    check(
        any(item["tx_id"] == DEMO_TX for item in transactions),
        f"không thấy giao dịch {DEMO_TX} trong danh sách",
    )

    step("gửi khiếu nại trùng lặp")
    try:
        created = request(
            base_url,
            "POST",
            "/api/v1/complaints",
            {
                "category": "tru_tien_hai_lan",
                "reason_code": "trung_2_lan_cung_don",
                "tx_id": DEMO_TX,
                "attachment": [],
            },
            token=customer_token,
        )
        ticket_id = created["ticket_id"]
        needs_dispatch = created.get("state") == "NEW"
    except SmokeError as exc:
        # Lần chạy trước dừng giữa chừng để lại một ticket còn mở cho đúng giao
        # dịch này. Chặn trùng là hành vi đúng, nên tiếp tục trên ticket đó thay
        # vì coi là lỗi.
        if "DUPLICATE_TICKET" not in str(exc):
            raise
        mine = request(base_url, "GET", "/api/v1/me/complaints", token=customer_token)["complaints"]
        open_ticket = next(
            (
                item
                for item in mine
                if item["tx_id"] == DEMO_TX
                and item["category"] == "tru_tien_hai_lan"
                and item["state_group"] != "da_giai_quyet"
            ),
            None,
        )
        check(open_ticket is not None, f"trùng ticket nhưng không tìm thấy ca đang mở cho {DEMO_TX}")
        ticket_id = open_ticket["ticket_id"]
        needs_dispatch = False
        step(f"dùng lại ticket còn mở {ticket_id} từ lần chạy trước")

    step("engine điều tra chạy")
    if needs_dispatch:
        request(base_url, "POST", "/api/v1/tickets", {"ticket_id": ticket_id})
    ticket = wait_for_state(base_url, ticket_id, customer_token, {"PENDING_APPROVAL"})
    check(
        ticket["classification"] == "trung_lap_ky_thuat",
        f"phân loại sai: {ticket['classification']}",
    )
    check(
        any("GD-3004" in item for item in ticket["evidence"]),
        f"thiếu bằng chứng giao dịch khớp: {ticket['evidence']}",
    )
    check(bool(ticket.get("state_label")), "thiếu state_label cho khách hàng")

    step("guardrail G1: chưa thực thi thì không nói đã hoàn tiền")
    customer_copy = f"{ticket.get('state_label', '')} {ticket.get('response_message') or ''}".lower()
    check(
        "đã hoàn tiền" not in customer_copy,
        f"vi phạm guardrail G1 tại state {ticket['state']}: {customer_copy!r}",
    )

    step("đề xuất được dựng với snapshot giao dịch")
    proposal = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}/proposal")
    check(
        proposal["status"] in {"AWAITING_APPROVAL", "AWAITING_SECOND_APPROVAL"},
        f"đề xuất phải đang chờ quyết định, nhận: {proposal['status']}",
    )
    check(proposal["amount"] == 3200000, f"số tiền đề xuất sai: {proposal['amount']}")
    check(proposal["txn_snapshot"] is not None, "đề xuất thiếu txn_snapshot")
    proposal_id = proposal["proposal_id"]

    step("nhân viên đăng nhập cổng kiểm soát")
    required_tier = proposal["recommended_tier"]
    staff_id = APPROVER_BY_TIER[required_tier]
    staff = request(
        base_url,
        "POST",
        "/api/v1/auth/staff/login",
        {"approver_id": staff_id, "passcode": STAFF_PASSCODE},
    )
    staff_token = staff["session_token"]
    check(
        staff["profile"]["tier"] == required_tier,
        f"cấp nhân viên không khớp hồ sơ: {staff['profile']} vs {required_tier}",
    )

    step("hồ sơ xuất hiện trong hàng chờ đúng cấp")
    queue = request(base_url, "GET", f"/api/v1/approval-queue?tier={required_tier}", token=staff_token)["proposals"]
    queued = next((item for item in queue if item["proposal_id"] == proposal_id), None)
    check(queued is not None, f"không thấy {proposal_id} trong hàng chờ")
    check(queued["customer_id"] == customer_id, "hàng chờ thiếu thông tin khách hàng")
    check(queued["classification"] == "trung_lap_ky_thuat", "hàng chờ thiếu kết luận điều tra")

    step("hồ sơ quyết định có đủ căn cứ và phản chứng")
    case = request(base_url, "GET", f"/api/v1/proposals/{proposal_id}/case", token=staff_token)
    check(bool(case["policy"]["clause_code"]), "hồ sơ thiếu mã điều khoản")
    check(len(case["risk_factors"]) > 0, "hồ sơ thiếu mục phản chứng")
    check(len(case["timeline"]) > 0, "hồ sơ thiếu vết xử lý")

    step("phê duyệt không kèm credential bị chặn")
    try:
        request(
            base_url,
            "POST",
            f"/api/v1/proposals/{proposal_id}/approve",
            {"approver_id": staff_id, "note": "không có token"},
        )
        raise SmokeError("phê duyệt không token lẽ ra phải bị chặn")
    except SmokeError as exc:
        check("401" in str(exc), f"phê duyệt không token phải trả 401, nhận: {exc}")

    step("nhân viên phê duyệt")
    # Ký theo trạng thái thật của hồ sơ, không theo thứ tự cố định: hồ sơ cấp L4
    # cần hai chữ ký của hai người khác nhau, và một lần chạy trước có thể đã để
    # lại chữ ký đầu tiên.
    already_signed = {entry["approver_id"] for entry in case["approval_chain"] if entry["decision"] == "APPROVED"}
    candidates = [approver for approver in (staff_id, SECOND_L4_ID) if approver not in already_signed]
    check(bool(candidates), f"không còn người duyệt hợp lệ; đã ký: {sorted(already_signed)}")

    if already_signed:
        step(f"tiếp tục hồ sơ đã có chữ ký của {sorted(already_signed)}")

    decision = {"status": proposal["status"]}
    for index, approver in enumerate(candidates):
        session = request(
            base_url,
            "POST",
            "/api/v1/auth/staff/login",
            {"approver_id": approver, "passcode": STAFF_PASSCODE},
        )
        decision = request(
            base_url,
            "POST",
            f"/api/v1/proposals/{proposal_id}/approve",
            {"approver_id": approver, "note": "Đã đối chiếu hai giao dịch trùng mã tham chiếu."},
            token=session["session_token"],
        )
        if decision["status"] == "APPROVED":
            break

        check(
            decision["status"] == "AWAITING_SECOND_APPROVAL",
            f"trạng thái sau chữ ký {index + 1} sai: {decision['status']}",
        )
        step(f"duyệt kép cấp {required_tier}: cần thêm chữ ký thứ hai")

        # Cùng một người không được ký cả hai lượt.
        try:
            request(
                base_url,
                "POST",
                f"/api/v1/proposals/{proposal_id}/approve",
                {"approver_id": approver, "note": "cùng một người ký hai lần"},
                token=session["session_token"],
            )
            raise SmokeError("cùng một người lẽ ra không ký được cả hai chữ ký")
        except SmokeError as exc:
            check(
                "400" in str(exc) or "403" in str(exc) or "409" in str(exc),
                f"ký trùng người phải bị chặn, nhận: {exc}",
            )

    check(decision["status"] == "APPROVED", f"hồ sơ chưa được duyệt xong: {decision['status']}")

    step("ticket đạt trạng thái cuối và câu chữ khách hàng đúng")
    settled = wait_for_state(base_url, ticket_id, customer_token, {"EXECUTED", "EXECUTION_FAILED"})
    check(settled["state"] == "EXECUTED", f"thực thi không thành công: {settled['state']}")
    check(
        "đã hoàn tiền" in settled["state_label"].lower(),
        f"câu chữ EXECUTED sai: {settled['state_label']!r}",
    )
    check(
        settled.get("response_message") is None,
        "thông điệp chặng điều tra bị giữ lại sau khi thực thi",
    )

    step("audit trail dựng lại được dòng thời gian")
    auditor = request(
        base_url,
        "POST",
        "/api/v1/auth/staff/login",
        {"approver_id": AUDIT_STAFF_ID, "passcode": STAFF_PASSCODE},
    )
    audit = request(base_url, "GET", f"/api/v1/tickets/{ticket_id}/audit", token=auditor["session_token"])
    check(audit["total_events"] > 0, "audit trail rỗng")
    actions = {entry["action"] for entry in audit["audit_trail"]}
    check("CREATE_TICKET" in actions, f"audit thiếu bước tạo ticket: {sorted(actions)}")
    check(
        all(len(entry["input_hash"]) == 64 for entry in audit["audit_trail"]),
        "audit trail có bản ghi thiếu mã băm SHA-256",
    )

    step("cấp dưới L4 không đọc được audit trail")
    lower = request(
        base_url,
        "POST",
        "/api/v1/auth/staff/login",
        {"approver_id": "nv_101", "passcode": STAFF_PASSCODE},
    )
    try:
        request(base_url, "GET", f"/api/v1/tickets/{ticket_id}/audit", token=lower["session_token"])
        raise SmokeError("cấp L1 lẽ ra không được đọc audit trail")
    except SmokeError as exc:
        check("403" in str(exc), f"L1 đọc audit phải trả 403, nhận: {exc}")

    print(f"\n✓ Luồng end-to-end đạt. Ticket {ticket_id}, đề xuất {proposal_id}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
        help="Địa chỉ API cần kiểm tra",
    )
    args = parser.parse_args()

    print(f"Kiểm tra end-to-end trên {args.base_url}")
    try:
        run(args.base_url)
    except SmokeError as exc:
        print(f"\n✗ {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

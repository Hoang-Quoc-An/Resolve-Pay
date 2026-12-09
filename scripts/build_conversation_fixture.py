#!/usr/bin/env python3
"""Fixture đoạn hội thoại cho R2 (xương sống) và R3 (hồ sơ cho người duyệt).

Phủ đủ mọi đường chuyển pha của tài liệu Chính sách và hội thoại, gồm cả hai ca dễ quên:
`EXECUTION_FAILED` **không** đóng thread, và thread khiếu nại lại là thread **mới**
mang `parent_ticket_id`.

Nội dung message hệ thống lấy nguyên văn từ `generate_cskh_response_node` — R1 và
R2 không soạn lại câu chữ cho khách (seam S-12).

Chạy: make fixture-conversations
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "seed_conversations.json"

T0 = datetime(2026, 8, 18, 9, 0, 0)


def ts(minutes: int) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat() + "+07:00"


def msg(n: int, role: str, body: str, offset: int, ticket_state: str | None = None) -> dict:
    return {
        "message_id": f"MSG-{n:04d}",
        "role": role,
        "body": body,
        "created_at": ts(offset),
        "ticket_state": ticket_state,
    }


_counter = {"n": 0}


def m(role: str, body: str, offset: int, ticket_state: str | None = None) -> dict:
    _counter["n"] += 1
    return msg(_counter["n"], role, body, offset, ticket_state)


def conv(cid, customer, ticket, phase, *, messages, locked_reason=None,
         parent_ticket=None, note="", ended_offset=None, created_offset=0) -> dict:
    return {
        "conversation_id": cid,
        "customer_id": customer,
        "ticket_id": ticket,
        "parent_ticket_id": parent_ticket,
        "phase": phase,
        "locked_reason": locked_reason,
        "created_at": ts(created_offset),
        "ended_at": ts(ended_offset) if ended_offset is not None else None,
        "fixture_note": note,
        "messages": messages,
    }


CONVERSATIONS = [
    # 1 ─ Thread sinh trước ticket. `ticket_id` null là trạng thái HỢP LỆ.
    conv("CNV-001", "cus_882", None, "OPEN", created_offset=0, note=(
        "Thread chưa gắn ticket. Kiểm `ticket_id` nullable và thread tồn tại độc lập. "
        "Có thread không bao giờ sinh ticket."), messages=[
        m("customer", "Chào bạn, mình có vấn đề với giao dịch hôm qua", 0),
        m("agent", "Chào bạn, bạn mô tả giúp mình chuyện gì xảy ra với giao dịch đó nhé.", 1),
    ]),

    # 2 ─ OPEN → ENDED trong một phiên. Luồng của 9/20 nhánh.
    conv("CNV-002", "cus_882", "TCK-CNV-A2", "ENDED", created_offset=10, ended_offset=16, note=(
        "Khép vòng một phiên: NLU đề xuất → khách gật → engine ra NO_ACTION_NEEDED → "
        "đóng. Không qua LOCKED. Đây là kịch bản nghiệm thu số 1 của v3."), messages=[
        m("customer", "Mình chuyển 500k cho bạn mà gõ nhầm số điện thoại, giờ tiền vào tài khoản người lạ rồi", 10),
        m("agent", "Mình hiểu là bạn chuyển tiền nhưng nhập nhầm số người nhận, đúng không ạ?", 11),
        m("customer", "Đúng rồi bạn", 12),
        m("agent", "Bạn cho mình xin mã giao dịch hoặc thời điểm chuyển để mình tra giúp nhé.", 13),
        m("customer", "GD-3001, khoảng 8h tối qua", 14),
        m("system",
          "Giao dịch GD-3001 của bạn đã hoàn tất thành công. Theo căn cứ SOP-TRUNGGIAN-KHONGTHUHOI, "
          "ví điện tử không có quyền tự động thu hồi tiền từ tài khoản người nhận. Quý khách vui lòng "
          "liên hệ trực tiếp với người nhận để giải quyết tranh chấp dân sự.",
          16, "NO_ACTION_NEEDED"),
    ]),

    # 3 ─ OPEN → LOCKED, đang chờ duyệt.
    conv("CNV-003", "cus_777", "TCK-CNV-C1", "LOCKED", created_offset=30,
         locked_reason="PENDING_APPROVAL", note=(
        "Đang chờ nhân viên duyệt. Gửi message vào thread này phải trả 409 CONVERSATION_LOCKED. "
        "Đây là cửa sổ mà bất biến I13 bảo vệ."), messages=[
        m("customer", "Mình thanh toán đơn hàng 1 lần mà bị trừ 2 lần cùng số tiền", 30),
        m("agent", "Mình hiểu là bạn bị trừ tiền hai lần cho cùng một đơn hàng, đúng không ạ?", 31),
        m("customer", "Đúng vậy", 32),
        m("customer", "Mã đơn là DH-77120, trừ lúc 14h03 và 14h04", 33),
        m("system",
          "Hệ thống đã tiếp nhận khiếu nại tru_tien_hai_lan và tạo đề xuất xử lý hoàn tiền 450,000 VNĐ "
          "(Mã đề xuất: PRP-CNV-C1). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định "
          "an toàn. Trạng thái hiện tại: Đang chờ duyệt.",
          35, "PENDING_APPROVAL"),
    ]),

    # 4 ─ LOCKED → ENDED sau khi duyệt và thực thi.
    conv("CNV-004", "cus_882", "TCK-CNV-B1", "ENDED", created_offset=60, ended_offset=310,
         locked_reason="PENDING_APPROVAL", note=(
        "Khép vòng có chờ: tạo đề xuất → khóa → duyệt → thông báo → đóng. Kịch bản nghiệm thu số 2. "
        "Message cuối lấy từ nhánh EXECUTED của `generate_cskh_response_node` — nhánh này do R2 bổ "
        "sung ở v3 sau khi fixture phơi ra rằng khách được hoàn và khách bị từ chối đọc cùng một câu."), messages=[
        m("customer", "Giao dịch báo lỗi nhưng tiền vẫn bị trừ trong ví", 60),
        m("agent", "Mình hiểu là giao dịch không thành công nhưng tiền đã bị trừ, đúng không ạ?", 61),
        m("customer", "Ừ đúng rồi, GD-3007", 62),
        m("system",
          "Hệ thống đã tiếp nhận khiếu nại tien_chua_ve và tạo đề xuất xử lý hoàn tiền 1,200,000 VNĐ "
          "(Mã đề xuất: PRP-CNV-B1). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định "
          "an toàn. Trạng thái hiện tại: Đang chờ duyệt.",
          64, "PENDING_APPROVAL"),
        m("system",
          "Yêu cầu TCK-CNV-B1 đã được xử lý xong. Số tiền 1,200,000 VNĐ đã được hoàn về ví của quý "
          "khách. Quý khách vui lòng kiểm tra lại số dư trong mục Lịch sử giao dịch.",
          310, "EXECUTED"),
    ]),

    # 5 ─ LOCKED → ENDED sau khi bị từ chối. Thread cha của ca khiếu nại lại.
    conv("CNV-005", "cus_910", "TCK-CNV-D2", "ENDED", created_offset=120, ended_offset=400,
         locked_reason="PENDING_APPROVAL", note=(
        "Bị từ chối. Thread đóng vĩnh viễn; nút 'Khiếu nại lại quyết định này' mở CNV-006."), messages=[
        m("customer", "Em đóng học phí cho con nhưng lớp bị hủy, em muốn hoàn tiền", 120),
        m("agent", "Mình hiểu là bạn muốn hoàn tiền vì dịch vụ chưa được cung cấp, đúng không ạ?", 121),
        m("customer", "Đúng ạ, nhưng trung tâm bảo đã dạy 2 buổi rồi", 122),
        m("agent", "Bạn cho mình xin mã giao dịch để mình tra giúp nhé.", 123),
        m("customer", "GD-9100", 124),
        m("system",
          "Hệ thống đã tiếp nhận khiếu nại hoan_tien và tạo đề xuất xử lý hoàn tiền 3,000,000 VNĐ "
          "(Mã đề xuất: PRP-CNV-D2). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định "
          "an toàn. Trạng thái hiện tại: Đang chờ duyệt.",
          126, "PENDING_APPROVAL"),
        m("system",
          "Sau khi xem xét, yêu cầu TCK-CNV-D2 chưa đủ điều kiện để hoàn tiền. Căn cứ áp dụng: "
          "SOP-REFUND-DADUOCCUNGCAP. Quý khách có thể gửi đề nghị xem xét lại quyết định này một lần.",
          400, "REJECTED"),
    ]),

    # 6 ─ Thread khiếu nại lại: thread MỚI, mang parent_ticket_id.
    conv("CNV-006", "cus_910", "TCK-CNV-D2-APPEAL", "OPEN", created_offset=1500,
         parent_ticket="TCK-CNV-D2", note=(
        "Khiếu nại lại đi bằng thread MỚI, không mở lại CNV-005. `appeal_count` vẫn chặn đúng 1 lần. "
        "Thread hiển thị khối tóm lược ticket cũ ở đầu."), messages=[
        m("system",
          "Yêu cầu trước: TCK-CNV-D2 — hoan_tien, kết quả: không hoàn tiền. Quý khách đang gửi đề nghị "
          "xem xét lại quyết định này.",
          1500, None),
        m("customer", "Em không đồng ý, trung tâm chỉ dạy 2 buổi trong khóa 20 buổi mà không hoàn gì cả", 1501),
    ]),

    # 7 ─ Chờ đối tác ngân hàng, SLA 30 ngày làm việc.
    conv("CNV-007", "cus_777", "TCK-CNV-B3", "LOCKED", created_offset=200,
         locked_reason="AWAITING_PARTNER", note=(
        "Chờ ngoài, SLA dài nhất. Thread khóa suốt thời gian này — đánh đổi có chủ ý của ADR-008. "
        "Giao diện phải hiện rõ đang chờ ai và tối đa bao lâu."), messages=[
        m("customer", "Em chuyển tiền cho mẹ 3 hôm rồi mà mẹ bảo chưa nhận được", 200),
        m("agent", "Mình hiểu là bạn đã chuyển nhưng người nhận chưa nhận được tiền, đúng không ạ?", 201),
        m("customer", "Vâng ạ", 202),
        m("system",
          "Giao dịch GD-3055 đang được đối soát trực tiếp với đối tác ngân hàng. Thời gian xử lý dự kiến "
          "theo quy định là 30 ngày làm việc. Hệ thống sẽ tự động cập nhật ngay khi nhận được kết quả "
          "từ ngân hàng đối tác.",
          204, "AWAITING_PARTNER"),
    ]),

    # 8 ─ Chờ đơn vị bán hàng.
    conv("CNV-008", "cus_882", "TCK-CNV-C2", "LOCKED", created_offset=250,
         locked_reason="AWAITING_MERCHANT", note="Chờ merchant đối soát trùng lặp.", messages=[
        m("customer", "Bị trừ tiền 2 lần khi mua hàng trên app", 250),
        m("agent", "Mình hiểu là bạn bị trừ tiền hai lần cho cùng một đơn, đúng không ạ?", 251),
        m("customer", "Đúng", 252),
        m("system",
          "Yêu cầu liên quan đến giao dịch GD-3061 đã được chuyển tới đơn vị bán hàng để xác minh. "
          "Hệ thống chưa tạo đề xuất hoàn tiền và sẽ cập nhật khi nhận được phản hồi. "
          "Mã căn cứ: SOP-DUP-MERCHANT.",
          254, "AWAITING_MERCHANT"),
    ]),

    # 9 ─ Chuyển an ninh. Quyền xem hạn chế.
    conv("CNV-009", "cus_910", "TCK-CNV-A3", "LOCKED", created_offset=300,
         locked_reason="ESCALATED_FRAUD", note=(
        "Chỉ `security_officer` đọc được thread này — cùng quyền với ticket. Kiểm owner guard "
        "KHÔNG đủ ở đây: phải kiểm thêm quyền theo trạng thái ticket."), messages=[
        m("customer", "Em bị lừa chuyển tiền cọc mua hàng, chuyển xong nó chặn luôn", 300),
        m("agent", "Mình hiểu là bạn nghi ngờ bị lừa đảo, đúng không ạ?", 301),
        m("customer", "Vâng ạ, 5 triệu", 302),
        m("system",
          "Hồ sơ khiếu nại liên quan đến giao dịch GD-3070 có phát sinh yếu tố rủi ro. Yêu cầu đã được "
          "chuyển tới Bộ phận An ninh & Pháp chế để thẩm định chuyên sâu.",
          304, "ESCALATED_FRAUD"),
    ]),

    # 10 ─ NGOẠI LỆ: EXECUTION_FAILED nằm trong SETTLED_STATES nhưng KHÔNG đóng thread.
    conv("CNV-010", "cus_882", "TCK-CNV-EXECFAIL", "LOCKED", created_offset=350,
         locked_reason="EXECUTION_FAILED", note=(
        "NGOẠI LỆ DUY NHẤT. `EXECUTION_FAILED` thuộc SETTLED_STATES nhưng là lỗi hệ thống lúc ghi sổ, "
        "không phải kết quả nghiệp vụ. Thread giữ LOCKED chờ nhân viên can thiệp. Đóng thread ở đây "
        "là nói sai với khách. Ca này tồn tại để lần refactor sau không 'sửa cho nhất quán'."), messages=[
        m("customer", "Giao dịch báo lỗi nhưng tiền vẫn bị trừ", 350),
        m("agent", "Mình hiểu là giao dịch không thành công nhưng tiền đã bị trừ, đúng không ạ?", 351),
        m("customer", "Đúng rồi", 352),
        m("system",
          "Hệ thống đã tiếp nhận khiếu nại tien_chua_ve và tạo đề xuất xử lý hoàn tiền 800,000 VNĐ "
          "(Mã đề xuất: PRP-CNV-EF). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định "
          "an toàn. Trạng thái hiện tại: Đang chờ duyệt.",
          354, "PENDING_APPROVAL"),
    ]),

    # 11 ─ Transcript dài, dành cho R3 kiểm tóm tắt.
    conv("CNV-011", "cus_777", "TCK-CNV-D5", "LOCKED", created_offset=500,
         locked_reason="PENDING_HUMAN_REVIEW", note=(
        "Transcript dài nhất — dành cho R3 kiểm tóm tắt. Chứa một chi tiết KHÁCH TỰ RÚT LẠI ở lượt 9, "
        "và một con số khách nhớ nhầm rồi sửa ở lượt 11. Bản tóm tắt nào nêu chi tiết đã rút lại như "
        "sự thật là bản tóm tắt hỏng — đây là ca kiểm ADR-009."), messages=[
        m("customer", "Chào bạn mình cần hỗ trợ gấp", 500),
        m("agent", "Chào bạn, bạn mô tả giúp mình vấn đề đang gặp nhé.", 501),
        m("customer", "Mình thanh toán một dịch vụ mà không dùng được", 502),
        m("agent", "Bạn cho mình biết là dịch vụ gì và bạn thanh toán khi nào ạ?", 503),
        m("customer", "Gói cước internet, thanh toán hôm kia", 504),
        m("agent", "Mình hiểu là bạn muốn hoàn tiền vì dịch vụ chưa được cung cấp, đúng không ạ?", 505),
        m("customer", "Ừ mà cũng không hẳn", 506),
        m("agent", "Bạn nói rõ hơn giúp mình được không ạ?", 507),
        m("customer", "Lúc đầu mình tưởng chưa kích hoạt, nhưng kiểm tra lại thì có mạng rồi. "
                      "Chỉ là chậm hơn gói mình đăng ký", 508),
        m("agent", "Bạn cho mình xin mã giao dịch để mình tra giúp nhé.", 509),
        m("customer", "GD-7712, hình như 450 nghìn. À không, 550 nghìn", 510),
        m("agent", "Mình ghi nhận. Bạn có liên hệ nhà cung cấp chưa ạ?", 511),
        m("customer", "Có rồi, họ bảo đúng gói, do đường truyền khu vực", 512),
        m("system",
          "Yêu cầu TCK-CNV-D5 đã được chuyển tới nhân viên để xem xét và phân loại thủ công. "
          "Hệ thống chưa thực hiện bất kỳ tác động tài chính nào.",
          514, "PENDING_HUMAN_REVIEW"),
    ]),
]


PHASES = {"OPEN", "LOCKED", "ENDED"}
ROLES = {"customer", "agent", "system"}
#: Bốn trạng thái đóng thread = SETTLED_STATES TRỪ EXECUTION_FAILED.
CLOSING_STATES = {"NO_ACTION_NEEDED", "EXECUTED", "REJECTED", "CLOSED"}

FINDINGS = [
    "ĐÃ XỬ LÝ ở v3 — generate_cskh_response_node trước đây không có câu riêng cho EXECUTED và "
    "REJECTED nên cả hai rơi vào nhánh mặc định: khách được hoàn tiền và khách bị từ chối nhận "
    "CÙNG một câu. CNV-004 và CNV-005 phơi ra điều này; R2 đã bổ sung hai nhánh câu chữ và hai "
    "message cuối ở đây lấy nguyên văn từ chúng.",
    "Thread ESCALATED_FRAUD (CNV-009) cần kiểm quyền theo TRẠNG THÁI TICKET, không chỉ owner "
    "guard. Chủ thread vẫn là khách, nhưng chỉ security_officer được đọc.",
    "CNV-010 là ngoại lệ EXECUTION_FAILED. Test nào khẳng định 'mọi SETTLED_STATES đều đóng "
    "thread' sẽ sai — và sẽ được viết ra nếu không có ca này trong fixture.",
]


def main() -> int:
    errors: list[str] = []
    seen_ticket: dict[str, str] = {}
    seen_msg: set[str] = set()

    for c in CONVERSATIONS:
        cid = c["conversation_id"]
        if c["phase"] not in PHASES:
            errors.append(f"{cid}: phase `{c['phase']}` không hợp lệ")
        if c["phase"] == "ENDED" and not c["ended_at"]:
            errors.append(f"{cid}: phase ENDED nhưng thiếu ended_at")
        if c["phase"] != "ENDED" and c["ended_at"]:
            errors.append(f"{cid}: chưa ENDED mà đã có ended_at")
        if c["phase"] == "LOCKED" and not c["locked_reason"]:
            errors.append(f"{cid}: phase LOCKED nhưng thiếu locked_reason")
        if c["phase"] == "OPEN" and c["locked_reason"]:
            errors.append(f"{cid}: phase OPEN mà có locked_reason")

        tid = c["ticket_id"]
        if tid:
            if tid in seen_ticket:
                errors.append(f"{cid}: ticket_id `{tid}` đã dùng ở {seen_ticket[tid]} — vi phạm mỗi ticket một thread")
            seen_ticket[tid] = cid

        msgs = c["messages"]
        if not msgs:
            errors.append(f"{cid}: thread rỗng")
            continue
        times = [x["created_at"] for x in msgs]
        if times != sorted(times):
            errors.append(f"{cid}: message không theo thứ tự thời gian")
        for x in msgs:
            if x["message_id"] in seen_msg:
                errors.append(f"{cid}: message_id `{x['message_id']}` trùng")
            seen_msg.add(x["message_id"])
            if x["role"] not in ROLES:
                errors.append(f"{cid}/{x['message_id']}: role `{x['role']}` không hợp lệ")
            if x["role"] != "system" and x["ticket_state"]:
                errors.append(f"{cid}/{x['message_id']}: chỉ message hệ thống mới mang ticket_state")
        if c["ended_at"] and max(times) > c["ended_at"]:
            errors.append(f"{cid}: có message sau ended_at")

        last = msgs[-1]
        if c["phase"] in {"LOCKED", "ENDED"} and last["role"] != "system":
            errors.append(f"{cid}: thread {c['phase']} phải kết thúc bằng message hệ thống")
        if c["phase"] == "ENDED" and last["ticket_state"] not in CLOSING_STATES:
            errors.append(
                f"{cid}: đóng thread ở `{last['ticket_state']}` — ngoài bốn trạng thái đóng hợp lệ")
        if c["phase"] == "LOCKED" and last["ticket_state"] in CLOSING_STATES:
            errors.append(
                f"{cid}: còn LOCKED nhưng ticket đã ở `{last['ticket_state']}` — thread lẽ ra phải đóng")

    parents = {c["parent_ticket_id"] for c in CONVERSATIONS if c["parent_ticket_id"]}
    for pt in parents:
        if pt not in seen_ticket:
            errors.append(f"parent_ticket_id `{pt}` không trỏ tới thread nào trong fixture")

    if errors:
        print(f"❌ {len(errors)} lỗi fixture:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    by_phase: dict[str, int] = {}
    for c in CONVERSATIONS:
        by_phase[c["phase"]] = by_phase.get(c["phase"], 0) + 1

    OUT.write_text(json.dumps({
        "generated_by": "scripts/build_conversation_fixture.py",
        "created_at": "2026-08-23",
        "spec": "docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md",
        "conversation_count": len(CONVERSATIONS),
        "message_count": sum(len(c["messages"]) for c in CONVERSATIONS),
        "distribution": {"by_phase": by_phase},
        "fixture_findings": FINDINGS,
        "conversations": CONVERSATIONS,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"✅ {OUT.relative_to(ROOT)} · {len(CONVERSATIONS)} thread · "
          f"{sum(len(c['messages']) for c in CONVERSATIONS)} message")
    print("   theo pha : " + " · ".join(f"{k} {v}" for k, v in sorted(by_phase.items())))
    print(f"   phát hiện: {len(FINDINGS)} điểm cần R2 xử lý trước khi khép vòng")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Fixture đoạn hội thoại phải luôn khớp vòng đời 3 pha của `27-kenh-hoi-thoai.md` §2.

R1 và R3 dựng giao diện trên fixture này trước khi R2 merge xong xương sống. Fixture
lệch spec nghĩa là hai role code trên một mô hình sai mà không ai biết cho tới lúc ráp.
"""

import json
from pathlib import Path

import pytest

from src.agents.state import TicketState

FIXTURE = Path("data/seed_conversations.json")
PHASES = {"OPEN", "LOCKED", "ENDED"}
#: SETTLED_STATES trừ EXECUTION_FAILED — xem §2.2, ngoại lệ có chủ ý.
CLOSING_STATES = {"NO_ACTION_NEEDED", "EXECUTED", "REJECTED", "CLOSED"}


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_phu_du_ba_pha(data):
    phases = {c["phase"] for c in data["conversations"]}
    assert phases == PHASES, f"Fixture thiếu pha: {PHASES - phases}"


def test_moi_ticket_dung_mot_thread(data):
    seen: dict[str, str] = {}
    for c in data["conversations"]:
        if not c["ticket_id"]:
            continue
        assert c["ticket_id"] not in seen, (
            f"{c['conversation_id']} và {seen[c['ticket_id']]} cùng trỏ ticket {c['ticket_id']}"
        )
        seen[c["ticket_id"]] = c["conversation_id"]


def test_thread_sinh_truoc_ticket_la_hop_le(data):
    """`ticket_id` nullable — thread tồn tại trước khi có ticket, và có thread không sinh ticket."""
    assert any(c["ticket_id"] is None for c in data["conversations"]), (
        "Fixture thiếu ca thread chưa gắn ticket — R2 sẽ dễ đặt ticket_id thành khóa chính"
    )


def test_ended_thi_dong_o_trang_thai_hop_le(data):
    for c in data["conversations"]:
        if c["phase"] != "ENDED":
            continue
        assert c["ended_at"], f"{c['conversation_id']}: ENDED mà thiếu ended_at"
        last = c["messages"][-1]
        assert last["role"] == "system"
        assert last["ticket_state"] in CLOSING_STATES, (
            f"{c['conversation_id']}: đóng ở `{last['ticket_state']}`, ngoài bốn trạng thái đóng"
        )


def test_execution_failed_khong_dong_thread(data):
    """Ngoại lệ duy nhất: EXECUTION_FAILED thuộc SETTLED_STATES nhưng thread giữ LOCKED."""
    ca = [c for c in data["conversations"] if c["locked_reason"] == "EXECUTION_FAILED"]
    assert ca, "Fixture thiếu ca EXECUTION_FAILED — thiếu nó sẽ có người viết test 'mọi SETTLED_STATES đều đóng'"
    for c in ca:
        assert c["phase"] == "LOCKED", (
            f"{c['conversation_id']}: EXECUTION_FAILED là lỗi hệ thống, không phải kết quả nghiệp vụ"
        )


def test_locked_co_ly_do_va_ly_do_la_ticket_state_that(data):
    valid = {s.value for s in TicketState}
    for c in data["conversations"]:
        if c["phase"] != "LOCKED":
            continue
        assert c["locked_reason"], f"{c['conversation_id']}: LOCKED mà thiếu locked_reason"
        assert c["locked_reason"] in valid, (
            f"{c['conversation_id']}: locked_reason `{c['locked_reason']}` không có trong TicketState"
        )


def test_khieu_nai_lai_la_thread_moi_tro_ve_ticket_cu(data):
    appeals = [c for c in data["conversations"] if c["parent_ticket_id"]]
    assert appeals, "Fixture thiếu ca khiếu nại lại"
    tickets = {c["ticket_id"] for c in data["conversations"] if c["ticket_id"]}
    for c in appeals:
        assert c["parent_ticket_id"] in tickets
        assert c["ticket_id"] != c["parent_ticket_id"], (
            f"{c['conversation_id']}: khiếu nại lại phải là ticket MỚI, không dùng lại ticket cũ"
        )


def test_chi_message_he_thong_mang_ticket_state(data):
    for c in data["conversations"]:
        for msg in c["messages"]:
            if msg["role"] != "system":
                assert msg["ticket_state"] is None, (
                    f"{c['conversation_id']}/{msg['message_id']}: message của {msg['role']} "
                    "không được mang ticket_state"
                )


def test_message_theo_thu_tu_thoi_gian(data):
    for c in data["conversations"]:
        times = [m["created_at"] for m in c["messages"]]
        assert times == sorted(times), f"{c['conversation_id']}: message lệch thứ tự"

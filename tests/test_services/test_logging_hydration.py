"""Nhật ký phải sống sót qua một lần khởi động lại tiến trình."""

from uuid import uuid4

import src.services.logging_service as logging_service
from src.services.logging_service import get_activity_logs, log_activity


def _ticket_id() -> str:
    """Mã riêng cho mỗi lần chạy.

    `data/pytest.db` không được dọn giữa các lần chạy, nên mã cố định sẽ cộng
    dồn bản ghi cũ và làm phép đếm ở đây sai lệch.
    """
    return f"TCK-HYDRATE-{uuid4().hex[:8].upper()}"


def _restart_process(monkeypatch):
    """Giả lập tiến trình vừa khởi động lại: bộ đệm rỗng, DB giữ nguyên."""
    monkeypatch.setattr(logging_service, "_activity_logs", [])
    monkeypatch.setattr(logging_service, "_hydrated", False)


def test_doc_lai_duoc_nhat_ky_cu_sau_khi_khoi_dong_lai(monkeypatch):
    """Bộ đệm rỗng thì nhật ký được dựng lại từ bảng SQL."""
    ticket_id = _ticket_id()
    log_activity(
        action="tool.get_transaction_status",
        ticket_id=ticket_id,
        output_summary="status=SUCCESS",
    )

    _restart_process(monkeypatch)

    actions = [log.action for log in get_activity_logs(ticket_id)]
    assert "tool.get_transaction_status" in actions


def test_van_doc_duoc_khi_bo_dem_da_co_dong_khac(monkeypatch):
    """Đây là ca hỏng thật: một dòng nền ghi vào bộ đệm ngay sau khi khởi động.

    Bản cũ dùng `_activity_logs or _hydrate_from_db()`, nên chỉ cần bộ đệm có
    đúng một phần tử là toàn bộ nhật ký cũ trong DB không bao giờ được đọc lên
    — khách mở lại khiếu nại cũ thì thấy danh sách bước trống trơn.
    """
    ticket_id = _ticket_id()
    log_activity(
        action="tool.check_fraud_signal",
        ticket_id=ticket_id,
        output_summary="fraud_flag=suspected",
    )

    _restart_process(monkeypatch)

    # Dòng nền kiểu `ledger_reconcile` chạy trước khi có ai mở trang.
    log_activity(action="ledger_reconcile", output_summary="accounts=7")

    actions = [log.action for log in get_activity_logs(ticket_id)]
    assert "tool.check_fraud_signal" in actions, "nhật ký cũ bị bộ đệm che mất"


def test_khong_nhan_doi_ban_ghi_sau_khi_nap(monkeypatch):
    """Nạp từ DB không được đếm trùng dòng mà tiến trình này vừa ghi."""
    _restart_process(monkeypatch)
    ticket_id = _ticket_id()

    log_activity(
        action="tool.propose_resolution",
        ticket_id=ticket_id,
        output_summary="proposal_id=RP-X",
    )
    log_activity(
        action="tool.request_human_approval",
        ticket_id=ticket_id,
        output_summary="status=AWAITING_APPROVAL",
    )

    actions = [log.action for log in get_activity_logs(ticket_id)]
    assert actions.count("tool.propose_resolution") == 1
    assert actions.count("tool.request_human_approval") == 1

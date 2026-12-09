"""Logging service dùng chung cho activity logs."""

import hashlib
import json
import logging
import os
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

from src.models.policy import ActivityLog

logger = logging.getLogger("ai20k_agent")
_activity_logs: list[ActivityLog] = []
_hydration_lock = threading.Lock()
_hydrated = False


def compute_sha256(data: Any) -> str:
    """Tính mã SHA-256 từ dữ liệu bất kỳ để bảo mật dữ liệu nhạy cảm (PDPA)."""
    if data is None:
        serialized = ""
    elif isinstance(data, str):
        serialized = data
    else:
        serialized = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def log_activity(
    action: str,
    ticket_id: str | None = None,
    actor: str = "SYSTEM",
    input_data: Any = None,
    input_hash: str | None = None,
    output_summary: str = "",
    approval_id: str | None = None,
    timestamp: str | None = None,
    db_session: Any | None = None,
    **metadata: Any,
) -> ActivityLog:
    """Append one normalized audit record while accepting legacy role metadata."""
    _ensure_hydrated()
    hash_payload = input_data if input_data is not None else metadata
    final_hash = input_hash if input_hash else compute_sha256(hash_payload)
    input_context = input_data if isinstance(input_data, dict) else {}
    safe_context = {key: value for key, value in {**metadata, **input_context}.items() if key in {"proposal_id"}}
    log_seq = len(_activity_logs) + 1
    log_id = f"LOG-{log_seq:06d}"

    log_entry = ActivityLog(
        log_id=log_id,
        ticket_id=ticket_id or "SYSTEM",
        actor=actor,
        action=action,
        input_hash=final_hash,
        output_summary=output_summary or json.dumps(metadata, ensure_ascii=False, default=str),
        approval_id=approval_id,
        timestamp=timestamp or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        context=safe_context,
    )

    _activity_logs.append(log_entry)
    _persist(
        log_entry,
        workflow_version_id=metadata.get("workflow_version_id"),
        db_session=db_session,
    )
    logger.info("[AUDIT_LOG] %s | ticket=%s | actor=%s | action=%s", log_entry.log_id, ticket_id, actor, action)
    return log_entry


def _persist(
    entry: ActivityLog,
    *,
    workflow_version_id: str | None = None,
    db_session: Any | None = None,
) -> None:
    """Ghi thêm một dòng vào bảng `activity_log`.

    Chỉ ghi thêm, không bao giờ sửa hay xóa — ràng buộc tuân thủ Điều 15a.

    Nuốt lỗi có chủ đích: nhật ký hỏng không được phép làm hỏng nghiệp vụ đang
    chạy. Nhưng phải kêu lên, vì mất vết là mất bằng chứng.
    """
    from sqlalchemy.exc import SQLAlchemyError

    from src.models.activity_log import ActivityLogRecord
    from src.services.db import SessionLocal

    record = ActivityLogRecord(
        log_id=f"{entry.log_id}-{uuid.uuid4().hex[:8]}",
        ticket_id=None if entry.ticket_id == "SYSTEM" else entry.ticket_id,
        actor=entry.actor,
        action=entry.action,
        input_hash=entry.input_hash,
        output_summary=entry.output_summary or "",
        approval_id=entry.approval_id,
        workflow_version_id=workflow_version_id,
        context=dict(entry.context or {}),
        timestamp=_parse_timestamp(entry.timestamp),
    )

    if db_session is not None:
        # Ghi cùng transaction nghiệp vụ. Mở SessionLocal thứ hai khi SQLite
        # đang giữ write lock khiến nhánh merchant shortfall bị treo timeout.
        db_session.add(record)
        return

    try:
        with SessionLocal.begin() as session:
            session.add(record)
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("Không ghi được activity_log xuống DB: %s", exc)


def _parse_timestamp(value: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(UTC)


def _hydrate_from_db() -> list[ActivityLog] | None:
    """Đọc toàn bộ nhật ký đã lưu từ bảng SQL.

    Trả `None` khi không đọc được — khác hẳn với đọc thành công mà bảng rỗng.
    Người gọi cần phân biệt hai ca này để biết có nên thử lại hay không.
    """
    from sqlalchemy import select
    from sqlalchemy.exc import SQLAlchemyError

    from src.models.activity_log import ActivityLogRecord
    from src.services.db import SessionLocal

    try:
        with SessionLocal() as session:
            records = session.scalars(
                select(ActivityLogRecord).order_by(ActivityLogRecord.timestamp, ActivityLogRecord.log_id)
            ).all()
    except SQLAlchemyError as exc:
        logger.warning("Không đọc được activity_log từ DB: %s", exc)
        return None

    return [
        ActivityLog(
            log_id=record.log_id,
            ticket_id=record.ticket_id or "SYSTEM",
            actor=record.actor,
            action=record.action,
            input_hash=record.input_hash,
            output_summary=record.output_summary,
            approval_id=record.approval_id,
            timestamp=record.timestamp.isoformat(),
            context=dict(record.context or {}),
        )
        for record in records
    ]


def _ensure_hydrated() -> None:
    """Nạp nhật ký đã lưu từ bảng SQL vào bộ đệm, đúng một lần mỗi tiến trình.

    Gọi ở cả đường đọc lẫn đường ghi, và luôn chạy trước khi có dòng mới nào
    được thêm vào bộ đệm. Nhờ vậy mọi thứ trong bộ đệm ngay sau khi nạp đều
    đến từ DB, còn cái thêm sau đó chắc chắn là mới — không sinh bản ghi trùng.

    Đọc DB hỏng thì **không** đánh dấu đã nạp, để lần sau thử lại: lúc tiến
    trình vừa lên, bảng có thể chưa kịp được tạo.
    """
    global _hydrated
    if _hydrated:
        return
    with _hydration_lock:
        if _hydrated:
            return
        restored = _hydrate_from_db()
        if restored is None:
            return
        # Chèn lên đầu: bản ghi đọc từ DB luôn cũ hơn bất cứ thứ gì tiến trình
        # này vừa sinh, nên thứ tự thời gian được giữ nguyên.
        _activity_logs[:0] = restored
        _hydrated = True


def get_activity_logs(ticket_id: str | None = None) -> list[ActivityLog]:
    """Lấy danh sách nhật ký vết truy vết (Audit Trail).

    Bộ nhớ trong tiến trình là bộ đệm làm việc; bảng SQL mới là nguồn bền vững.
    Tiến trình vừa khởi động lại thì nhật ký được dựng lại từ bảng — đó là điểm
    khác biệt so với v1, nơi khởi động lại là mất sạch.
    """
    _ensure_hydrated()
    if ticket_id:
        return [log for log in _activity_logs if log.ticket_id == ticket_id]
    return list(_activity_logs)


def _seed_initial_activity_logs() -> None:
    if not _activity_logs:
        log_activity(
            ticket_id="TCK-DEMO-G2-001",
            actor="CUSTOMER",
            action="CREATE_TICKET",
            input_data={"customer_id": "cus_882", "tx_id": "GD-3003", "category": "tru_tien_hai_lan"},
            output_summary="Khách hàng gửi khiếu nại trừ tiền hai lần cho giao dịch GD-3003",
            timestamp="2026-08-13T15:30:00Z",
        )
        log_activity(
            ticket_id="TCK-DEMO-G2-001",
            actor="AI_AGENT",
            action="LOOKUP_POLICY",
            input_data={"clause_code": "SOP-DUP-INTERNAL", "at": "2026-08-13T15:30:00Z"},
            output_summary="Đã tra cứu thành công chính sách SOP-DUP-INTERNAL",
            timestamp="2026-08-13T15:31:00Z",
        )
        log_activity(
            ticket_id="TCK-DEMO-G2-001",
            actor="nv_103",
            action="REJECT_PROPOSAL",
            input_data={"proposal_id": "RP-000123", "reason": "Cần kiểm tra kỹ hơn thẩm quyền cấp L3"},
            output_summary="Từ chối đề xuất hoàn tiền cấp L2",
            timestamp="2026-08-13T15:32:00Z",
        )
        log_activity(
            ticket_id="TCK-000456",
            actor="CUSTOMER",
            action="CREATE_TICKET",
            input_data={"customer_id": "cus_882", "tx_id": "GD-0001"},
            output_summary="Ghi nhận khiếu nại thành công",
            timestamp="2026-08-13T15:30:00Z",
        )
        log_activity(
            ticket_id="TCK-REJECTED-01",
            actor="CUSTOMER",
            action="CREATE_TICKET",
            input_data={"customer_id": "cus_882", "tx_id": "GD-0002"},
            output_summary="Tạo ticket khiếu nại",
            timestamp="2026-08-13T15:30:00Z",
        )
        log_activity(
            ticket_id="TCK-REJECTED-01",
            actor="nv_103",
            action="REJECT_PROPOSAL",
            input_data={"proposal_id": "RP-OLD-01"},
            output_summary="Từ chối đề xuất cấp L2",
            timestamp="2026-08-13T15:35:00Z",
        )


if os.getenv("ENABLE_DEMO_FIXTURES", "false").lower() == "true":
    _seed_initial_activity_logs()

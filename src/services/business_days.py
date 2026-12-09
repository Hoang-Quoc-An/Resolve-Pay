"""Module tính toán ngày làm việc & SLA deadline (bỏ qua ngày lễ & cuối tuần) - NV3/NV4."""

from datetime import datetime, timedelta
from pathlib import Path

import yaml

HOLIDAYS_FILE = Path(__file__).parent.parent.parent / "data" / "holidays.yaml"


def load_holidays() -> set[str]:
    """Load danh sách ngày lễ dạng YYYY-MM-DD từ holidays.yaml."""
    if not HOLIDAYS_FILE.exists():
        return set()

    try:
        with open(HOLIDAYS_FILE, encoding="utf-8") as f:
            data = yaml.safe_load(f)
            holidays = data.get("holidays_2026", [])
            return set(str(h) for h in holidays)
    except Exception:
        return set()


def is_business_day(date_obj: datetime, holidays: set[str]) -> bool:
    """Kiểm tra một ngày có phải ngày làm việc hay không (T2-T6 và không phải ngày lễ)."""
    # 5: Thứ 7, 6: Chủ nhật
    if date_obj.weekday() in (5, 6):
        return False
    date_str = date_obj.strftime("%Y-%m-%d")
    if date_str in holidays:
        return False
    return True


def add_business_days(
    start_dt: datetime | str | None = None,
    n_days: int = 0,
    n_hours: float = 0.0,
) -> str:
    """Tính thời điểm deadline (ISO8601) sau n ngày/giờ làm việc.

    Args:
        start_dt: Thời điểm bắt đầu (datetime hoặc chuỗi ISO), mặc định là utcnow()
        n_days: Số ngày làm việc cần cộng thêm
        n_hours: Số giờ làm việc cần cộng thêm (nếu < 24h)

    Returns:
        str: Chuỗi thời gian deadline định dạng ISO8601
    """
    if start_dt is None:
        curr = datetime.utcnow()
    elif isinstance(start_dt, str):
        curr = datetime.fromisoformat(start_dt.replace("Z", "+00:00")).replace(tzinfo=None)
    else:
        curr = start_dt

    holidays = load_holidays()

    # Nếu cộng theo giờ (ví dụ 2h hoặc 4h SLA)
    if n_hours > 0 and n_days == 0:
        added_hours = 0.0
        while added_hours < n_hours:
            curr += timedelta(hours=1)
            if is_business_day(curr, holidays):
                added_hours += 1.0

    # Nếu cộng theo ngày
    elif n_days > 0:
        added_days = 0
        while added_days < n_days:
            curr += timedelta(days=1)
            if is_business_day(curr, holidays):
                added_days += 1

    return curr.isoformat() + "Z"

"""Service xử lý & tra cứu chính sách (Policy Registry & Resolver) - Role 4."""

from datetime import date, datetime
from pathlib import Path

import yaml

from src.models.policy import (
    Policy,
    PolicyCitationConfigurationError,
    PolicyNotEffectiveError,
    PolicyOverlapError,
)

# Registry lưu trữ danh sách các điều khoản chính sách trong RAM
_policy_registry: list[Policy] = []


def load_policies_from_yaml(yaml_path: str | Path = "data/policies.yaml") -> list[Policy]:
    """Nạp 20 điều khoản chính sách từ file policies.yaml vào registry."""
    global _policy_registry
    path = Path(yaml_path)

    if not path.exists():
        # Tìm đường dẫn tương đối từ gốc project
        root_path = Path(__file__).parent.parent.parent / yaml_path
        if root_path.exists():
            path = root_path
        else:
            raise FileNotFoundError(f"Không tìm thấy file cấu hình chính sách: {yaml_path}")

    with open(path, encoding="utf-8") as f:
        raw_data = yaml.safe_load(f) or []

    loaded_policies = [Policy(**item) for item in raw_data]
    _policy_registry = loaded_policies
    return _policy_registry


def get_policy_registry() -> list[Policy]:
    """Lấy danh sách các điều khoản chính sách hiện có."""
    if not _policy_registry:
        load_policies_from_yaml()
    return _policy_registry


def _parse_date(val: str | datetime | date) -> date:
    """Chuyển đổi chuỗi ISO / datetime thành date object để so sánh biên hiệu lực."""
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, str):
        # Hỗ trợ format YYYY-MM-DD hoặc ISO8601 (YYYY-MM-DDTHH:MM:SS)
        clean_str = val.split("T")[0].split(" ")[0]
        return datetime.strptime(clean_str, "%Y-%m-%d").date()
    raise ValueError(f"Kiểu dữ liệu thời gian không hợp lệ: {type(val)}")


def resolve_policy(clause_code: str, transaction_created_at: str | datetime | date) -> Policy:
    """Tra cứu điều khoản chính sách có hiệu lực tại THỜI ĐIỂM GIAO DỊCH (transaction.created_at).

    Args:
        clause_code: Mã tham chiếu chính sách bất biến (VD: "SOP-DUP-INTERNAL")
        transaction_created_at: Thời điểm diễn ra giao dịch (không dùng now())

    Returns:
        Policy: Điều khoản chính sách duy nhất có hiệu lực

    Raises:
        PolicyNotEffectiveError: Nếu không có điều khoản nào hiệu lực tại thời điểm đó (HTTP 409)
        PolicyOverlapError: Nếu phát hiện >1 điều khoản chồng lấn khoảng hiệu lực (HTTP 409)
    """
    registry = get_policy_registry()
    tx_date = _parse_date(transaction_created_at)

    matches: list[Policy] = []
    for pol in registry:
        if pol.clause_code != clause_code:
            continue

        eff_from = _parse_date(pol.effective_from)
        eff_to = _parse_date(pol.effective_to) if pol.effective_to else None

        # Kiểm tra khoảng hiệu lực: effective_from <= tx_date <= effective_to
        if eff_from <= tx_date:
            if eff_to is None or tx_date <= eff_to:
                matches.append(pol)

    if len(matches) == 0:
        raise PolicyNotEffectiveError(clause_code=clause_code, tx_date=str(tx_date))

    if len(matches) > 1:
        raise PolicyOverlapError(clause_code=clause_code, count=len(matches))

    return matches[0]


def get_policy_citation(
    clause_code: str,
    transaction_created_at: str | datetime | date | None = None,
) -> dict[str, object] | None:
    """Đọc nguyên đoạn trích từ tài liệu gốc, tuyệt đối không sao chép từ YAML.

    Nếu caller có thời điểm giao dịch thì chính phiên bản hiệu lực tại mốc đó
    được chọn. Không có mốc chỉ dùng cho tra cứu chính sách chung và lấy phiên
    bản đang hiệu lực hôm nay.
    """
    lookup_at = transaction_created_at or datetime.utcnow()
    try:
        policy = resolve_policy(clause_code, lookup_at)
    except PolicyNotEffectiveError:
        if not any(item.clause_code == clause_code for item in get_policy_registry()):
            return None
        raise

    if not policy.source_doc or not policy.anchor_text:
        raise PolicyCitationConfigurationError(
            f"Điều khoản {clause_code} thiếu source_doc hoặc anchor_text trong policy registry"
        )

    policy_root = (Path(__file__).resolve().parents[2] / "data" / "policy_docs").resolve()
    source_path = (policy_root / policy.source_doc).resolve()
    try:
        source_path.relative_to(policy_root)
    except ValueError as exc:
        raise PolicyCitationConfigurationError(f"source_doc không hợp lệ: {policy.source_doc}") from exc
    if not source_path.is_file():
        raise PolicyCitationConfigurationError(f"Không tìm thấy file nguồn: {policy.source_doc}")

    content = source_path.read_text(encoding="utf-8")
    occurrences = content.count(policy.anchor_text)
    if occurrences != 1:
        raise PolicyCitationConfigurationError(
            f"Anchor của {clause_code} phải xuất hiện đúng một lần trong {policy.source_doc}; hiện có {occurrences}"
        )
    start = content.index(policy.anchor_text)
    next_section = content.find("\n## ", start + len(policy.anchor_text))
    excerpt = content[start : next_section if next_section != -1 else len(content)].strip()
    if not excerpt:
        raise PolicyCitationConfigurationError(f"Không trích được nội dung cho điều khoản {clause_code}")

    return {
        "clause_code": policy.clause_code,
        "source_type": policy.source_type.value,
        "source_doc": policy.source_doc,
        "page": policy.page,
        "anchor_text": policy.anchor_text,
        "excerpt": excerpt,
        "citation_customer": policy.citation_customer,
    }

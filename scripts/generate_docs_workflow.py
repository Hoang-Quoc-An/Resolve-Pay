"""Sinh bản in workflow ACTIVE trong thư mục dữ liệu từ registry.

    make docs-workflow

Doc drift là kiểu hỏng số một của hệ config-driven. Một bảng 20 dòng viết tay,
cạnh một registry mà quản lý sửa được qua UI, sẽ lệch nhau trong tuần đầu tiên
— và lúc đó tài liệu không chỉ vô dụng mà còn có hại, vì người đọc tin vào một
quy trình hệ thống không còn chạy.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.interpreter import Rule, get_active_workflow  # noqa: E402

OUTPUT = ROOT / "data" / "workflow_versions" / "active-rules.md"

CATEGORY_TITLES = {
    "chuyen_nham": "Bảng A — `chuyen_nham`",
    "tien_chua_ve": "Bảng B — `tien_chua_ve`",
    "tru_tien_hai_lan": "Bảng C — `tru_tien_hai_lan`",
    "hoan_tien": "Bảng D — `hoan_tien`",
}


def _condition(rule: Rule) -> str:
    if not rule.when:
        return "_catch-all_"
    parts = []
    for fact, expected in rule.when.items():
        if isinstance(expected, dict):
            operators = ", ".join(f"{op} {value}" for op, value in expected.items())
            parts.append(f"`{fact}` {operators}")
        else:
            parts.append(f"`{fact}` = `{str(expected).lower() if isinstance(expected, bool) else expected}`")
    return " và ".join(parts)


def _outcome(rule: Rule) -> str:
    then = rule.then
    bits = [f"`{then.get('target_state')}`"]
    if then.get("creates_proposal"):
        bits.append(f"proposal `{then.get('option')}` ← `{then.get('amount_source')}`")
    if then.get("hitl_required"):
        bits.append("HITL")
    if then.get("escalate_reason"):
        bits.append(f"escalate `{then['escalate_reason']}`")
    if then.get("sla_days"):
        bits.append(f"SLA {then['sla_days']} ngày làm việc")
    return " · ".join(bits)


def render() -> str:
    workflow = get_active_workflow()
    total = sum(len(rules) for rules in workflow.rules_by_category.values())
    lines = [
        "---",
        "Tên tài liệu: Bộ rule nền — workflow_version đang ACTIVE",
        "Trạng thái: Sinh tự động",
        "Áp dụng cho: v2",
        "Nguồn sự thật: workflow registry (file này chỉ là bản in ra)",
        f"Cập nhật: {datetime.now(UTC).strftime('%d/%m/%Y')}",
        "---",
        "",
        "> ⚙️ **File này do máy sinh. Đừng sửa tay.**",
        "> Lệnh sinh: `make docs-workflow` — đọc bản `ACTIVE` trong registry và in ra đây.",
        "> Sửa rule thì sửa trong registry (màn W2), rồi chạy lại lệnh trên.",
        "",
        f"**Bản đang chạy:** `{workflow.version_id}` · semver `{workflow.semver}` · "
        f"trạng thái `{workflow.status}` · {total} rule",
        "",
        "Rule duyệt theo `priority` tăng dần và **dừng ở rule đầu tiên khớp**. Vì vậy thứ tự",
        "trong mỗi bảng dưới đây chính là thứ tự engine xét.",
        "",
    ]

    for category in ("chuyen_nham", "tien_chua_ve", "tru_tien_hai_lan", "hoan_tien"):
        rules = workflow.rules_by_category.get(category, ())
        if not rules:
            continue
        lines += [
            f"## {CATEGORY_TITLES.get(category, category)}",
            "",
            "| # | `priority` | Điều kiện | `classification` | Kết quả | Căn cứ |",
            "|---|---|---|---|---|---|",
        ]
        for rule in rules:
            lines.append(
                f"| `{rule.rule_id}` | {rule.priority} | {_condition(rule)} | "
                f"`{rule.then.get('classification')}` | {_outcome(rule)} | `{rule.then.get('clause_code')}` |"
            )
        lines.append("")

    lines += [
        "## Ranh giới",
        "",
        "Bốn thứ dưới đây **không phải rule** và không nằm trong bảng trên:",
        "",
        "| Hành vi | Nằm ở đâu |",
        "|---|---|",
        "| `reason_code = \"khac\"` → `PENDING_HUMAN_REVIEW` | Node **trước** interpreter |",
        "| Tiêu chí trùng lặp | `check_duplicate_transaction` |",
        "| Validate form tiếp nhận | Tầng API, chạy trước interpreter |",
        "| Owner guard | Trong cả 5 tool đọc dữ liệu |",
        "",
        "Ánh xạ `option` → nguồn tài trợ cũng nằm trong lõi đóng, không cấu hình qua UI:",
        "sai một dòng ở đó là tạo tiền. Xem ADR-005.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    content = render()
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"Đã sinh {OUTPUT.relative_to(ROOT)} từ bản ACTIVE ({len(content.splitlines())} dòng)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

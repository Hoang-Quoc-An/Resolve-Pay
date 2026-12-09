"""Dựng corpus quyết định của R2: mỗi rule một ca điển hình, kèm `decision_trace`.

    .venv/bin/python scripts/build_corpus.py

Mỗi ca chạy qua **đúng node engine thật**, không phải qua một bản mô phỏng
riêng — nếu node đổi hành vi thì corpus dựng lại sẽ khác, và test replay sẽ
nói ra điều đó.

Output tool được tổng hợp có kiểm soát thay vì lấy từ DB: một số nhánh cần
trạng thái đối tác hoặc tín hiệu gian lận cụ thể mà seed không có sẵn, và
corpus phải phủ **mọi** rule chứ không chỉ những rule may mắn có dữ liệu.
Đây cũng là lý do `26-corpus-backtest.md` §6 bắt replay đọc `fact_dict` đã ghi
thay vì gọi lại tool: dữ liệu hôm nay không phải dữ liệu lúc xử lý.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("TESTING", "true")
os.environ.setdefault("APP_ENV", "test")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.interpreter import get_active_workflow  # noqa: E402
from src.agents.nodes import decision_nodes  # noqa: E402

CORPUS_FILE = ROOT / "data" / "corpus" / "r2_decision_corpus.json"

TX_CREATED_AT = "2026-08-05T11:15:00Z"
TX_AMOUNT = 1_000_000
DUPLICATE_AMOUNT = 1_200_000

# rule_id → (mô tả, category, ghi đè fact đầu vào)
SCENARIOS: list[tuple[str, str, str, dict[str, Any]]] = [
    ("A1", "chuyen_nham", "Không có giao dịch SUCCESS tương ứng", {"tx_status": "FAILED"}),
    ("A2", "chuyen_nham", "Chuyển nhầm nhưng giao dịch hợp lệ", {"fraud": ("none", "low")}),
    ("A3", "chuyen_nham", "Chuyển nhầm có dấu hiệu gian lận", {"fraud": ("suspected", "medium")}),
    ("A4", "chuyen_nham", "Chuyển nhầm đã xác nhận gian lận", {"fraud": ("confirmed", "high")}),
    ("B1", "tien_chua_ve", "Giao dịch lỗi treo, tiền đã bị trừ", {"tx_status": "FAILED", "money_deducted": True}),
    ("B2", "tien_chua_ve", "Giao dịch thất bại, tiền chưa bị trừ", {"tx_status": "FAILED", "money_deducted": False}),
    ("B3", "tien_chua_ve", "Đối tác chậm đối soát", {"tx_status": "PROCESSING", "partner": "delayed"}),
    ("B4", "tien_chua_ve", "Đối tác báo lỗi", {"tx_status": "PROCESSING", "partner": "failed_at_partner"}),
    ("B5", "tien_chua_ve", "Đối tác đã xử lý đúng hạn", {"tx_status": "PENDING", "partner": "on_time"}),
    ("B6", "tien_chua_ve", "Giao dịch SUCCESS, khách báo chưa nhận", {"tx_status": "SUCCESS"}),
    ("C1", "tru_tien_hai_lan", "Trùng lặp nội bộ", {"duplicate": "internal"}),
    ("C2", "tru_tien_hai_lan", "Trùng lặp phía merchant bên thứ ba", {"duplicate": "merchant_third_party"}),
    ("C3", "tru_tien_hai_lan", "Hold chưa release, không phải trùng lặp", {"duplicate": "none"}),
    ("D1a", "hoan_tien", "Học phí chưa được cung cấp", {"merchant_type": "hoc_phi", "service_delivered": False}),
    (
        "D1b",
        "hoan_tien",
        "Hóa đơn dịch vụ chưa được cung cấp",
        {"merchant_type": "hoa_don_dich_vu", "service_delivered": False},
    ),
    ("D2a", "hoan_tien", "Học phí đã được cung cấp", {"merchant_type": "hoc_phi", "service_delivered": True}),
    (
        "D2b",
        "hoan_tien",
        "Hóa đơn dịch vụ đã được cung cấp",
        {"merchant_type": "hoa_don_dich_vu", "service_delivered": True},
    ),
    ("D3", "hoan_tien", "Nạp điện thoại ghi có tức thì", {"merchant_type": "nap_dien_thoai"}),
    ("D4", "hoan_tien", "Ứng dụng bên thứ ba", {"merchant_type": "ung_dung_ben_thu_ba"}),
    ("D5", "hoan_tien", "Merchant type ngoài danh mục", {"merchant_type": "khac"}),
]


def _defaults() -> dict[str, Any]:
    return {
        "tx_status": "SUCCESS",
        "money_deducted": True,
        "fraud": ("none", "low"),
        "partner": "on_time",
        "duplicate": "none",
        "merchant_type": "hoc_phi",
        "service_delivered": False,
    }


def _duplicate_info(case: dict[str, Any]) -> dict[str, Any]:
    if case["duplicate"] == "none":
        return {"duplicate_confirmed": False, "matched_tx_id": None, "duplicate_amount": 0, "source": None}
    return {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-CORPUS-DUP",
        "duplicate_amount": DUPLICATE_AMOUNT,
        "source": case["duplicate"],
        "time_gap_seconds": 8,
    }


def _install_tool_stubs(case: dict[str, Any]) -> dict[str, Any]:
    """Thay 5 đường gọi tool bằng output tổng hợp; trả về bản gốc để khôi phục."""
    fraud_flag, risk_score = case["fraud"]
    original = {
        name: getattr(decision_nodes, name)
        for name in (
            "fetch_transaction_status",
            "fetch_transaction_history",
            "fetch_duplicate_transaction",
            "fetch_partner_bank_status",
            "fetch_fraud_signal",
            "fetch_human_escalation",
            "log_activity",
        )
    }
    decision_nodes.log_activity = lambda *args, **kwargs: None
    decision_nodes.fetch_transaction_status = lambda tx_id, user_id: {
        "tx_id": tx_id,
        "status": case["tx_status"],
        "amount": TX_AMOUNT,
        "currency": "VND",
        "owner_id": "cus_882",
        "counterparty_id": "cus_910",
        "merchant_id": "m_772",
        "reference_code": "DH-CORPUS",
        "money_deducted": case["money_deducted"],
        "created_at": TX_CREATED_AT,
    }
    decision_nodes.fetch_transaction_history = lambda account_id, time_range, user_id: {"transactions": []}
    decision_nodes.fetch_duplicate_transaction = lambda tx_id, user_id: _duplicate_info(case)
    decision_nodes.fetch_partner_bank_status = lambda tx_id, user_id: {
        "partner_status": case["partner"],
        "eta_hours": 6 if case["partner"] == "delayed" else None,
        "partner_reference": "BANK-REF-CORPUS",
    }
    decision_nodes.fetch_fraud_signal = lambda tx_id, user_id: {
        "fraud_flag": fraud_flag,
        "risk_score": risk_score,
        "reasons": [],
    }
    decision_nodes.fetch_human_escalation = lambda ticket_id, reason: {
        "ticket_id": ticket_id,
        "state": "ESCALATED_FRAUD",
    }
    return original


async def _run_case(rule_id: str, category: str, description: str, overrides: dict[str, Any]) -> dict[str, Any]:
    case = {**_defaults(), **overrides}
    workflow = get_active_workflow()
    original = _install_tool_stubs(case)
    try:
        result = await decision_nodes.investigate_and_classify_node(
            {
                "ticket_id": f"TCK-CORPUS-{rule_id}",
                "customer_id": "cus_882",
                "authenticated_user_id": "cus_882",
                "account_id": "acc_882",
                "tx_id": f"GD-CORPUS-{rule_id}",
                "category": category,
                "form_data": {
                    "otp_verified": True,
                    "account_id": "acc_882",
                    "merchant_type": case["merchant_type"],
                    "service_delivered": case["service_delivered"],
                },
                "state": "INVESTIGATING",
                "workflow_version_id": workflow.version_id,
                "activity_logs": [],
            }
        )
    finally:
        for name, value in original.items():
            setattr(decision_nodes, name, value)

    trace = result["decision_trace"]
    if trace["rule_id"] != rule_id:
        raise SystemExit(f"Ca {rule_id} lại khớp rule {trace['rule_id']}; kịch bản chưa chạm đúng nhánh")

    return {
        "case_id": f"R2-{rule_id}",
        "rule_id": rule_id,
        "category": category,
        "description": description,
        "workflow_version_id": trace["workflow_version_id"],
        "workflow_semver": trace["workflow_semver"],
        "fact_dict": trace["fact_dict"],
        "facts_read": trace["facts_read"],
        "outcome": trace["outcome"],
        "observed": {
            "classification": result["classification"],
            "clause_code": result["clause_code"],
            "state": result["state"],
            "hitl_required": result["hitl_required"],
            "evidence": list(result.get("evidence") or []),
            "creates_proposal": result.get("proposal") is not None,
        },
    }


async def main() -> None:
    cases = [
        await _run_case(rule_id, category, description, overrides)
        for rule_id, category, description, overrides in SCENARIOS
    ]

    workflow = get_active_workflow()
    covered = {case["rule_id"] for case in cases}
    all_rules = {rule.rule_id for rules in workflow.rules_by_category.values() for rule in rules}
    if covered != all_rules:
        raise SystemExit(f"Corpus không phủ hết rule. Thiếu: {sorted(all_rules - covered)}")

    CORPUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_by": "scripts/build_corpus.py",
        "workflow_version_id": workflow.version_id,
        "workflow_semver": workflow.semver,
        "case_count": len(cases),
        "cases": cases,
    }
    with CORPUS_FILE.open("w", encoding="utf-8") as corpus_file:
        json.dump(payload, corpus_file, ensure_ascii=False, indent=2)
        corpus_file.write("\n")

    print(f"Đã ghi {len(cases)} ca vào {CORPUS_FILE.relative_to(ROOT)}")
    for case in cases:
        print(f"  {case['rule_id']:4s} {case['observed']['classification']:24s} → {case['observed']['state']}")


if __name__ == "__main__":
    asyncio.run(main())

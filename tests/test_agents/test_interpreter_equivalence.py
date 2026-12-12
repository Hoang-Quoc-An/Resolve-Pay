"""Cổng tương đương v1 ↔ interpreter cho 18 nhánh của ma trận A/B/C/D.

Từ vựng fact là đóng và hữu hạn (`docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §2), nên
mọi tổ hợp giá trị hợp lệ mà mỗi bảng đọc đều sinh được. Ảnh chụp trong
``tests/golden/v1_engine_matrix.json`` được sinh từ engine v1 (18 nhánh if/else)
*trước* khi refactor; test này chạy lại đúng những tổ hợp đó qua engine hiện tại
và bắt buộc kết quả trùng khít.

Ảnh chụp giữ cả trình tự gọi tool và câu lý do chuyển trạng thái, nên một thay
đổi làm mất một lời gọi tool hay đổi một chuỗi lý do cũng bị bắt — không chỉ
bốn giá trị đầu ra của nhánh.

Lệch một ca = hành vi đã đổi. Sửa ảnh chụp cho xanh lại là tự bỏ cổng này.
"""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path
from typing import Any

import pytest

from src.agents.nodes import decision_nodes
from src.agents.nodes.decision_nodes import investigate_and_classify_node
from src.agents.state import TicketState

GOLDEN_FILE = Path(__file__).resolve().parents[1] / "golden" / "v1_engine_matrix.json"

# --------------------------------------------------------------------------
# Từ vựng fact đóng — §2 của 24-workflow-dsl.md
# --------------------------------------------------------------------------

TX_STATUSES = ("SUCCESS", "FAILED", "PENDING", "PROCESSING")
MONEY_DEDUCTED = (True, False)
FRAUD_SIGNALS = (
    ("none", "low"),
    ("suspected", "medium"),
    ("confirmed", "high"),
)
PARTNER_OUTCOMES = ("on_time", "delayed", "failed_at_partner", "__timeout__")
DUPLICATE_OUTCOMES = ("none", "internal", "merchant_third_party")
ACCOUNT_PRESENCE = (True, False)
MERCHANT_TYPES = (
    "hoc_phi",
    "hoa_don_dich_vu",
    "nap_dien_thoai",
    "ung_dung_ben_thu_ba",
    "khac",
    "__missing__",
)
SERVICE_DELIVERED = (True, False, "__missing__", "khong_phai_bool")

TX_CREATED_AT = "2026-08-05T11:15:00Z"
TX_AMOUNT = 1_000_000
DUPLICATE_AMOUNT = 1_200_000

_PROPOSAL_ID = re.compile(r"RP-[0-9A-F]{6}")


# --------------------------------------------------------------------------
# Dựng output tool tổng hợp cho một tổ hợp fact
# --------------------------------------------------------------------------


def _tx_info(case: dict[str, Any]) -> dict[str, Any]:
    if case.get("tx_error") == "TX_NOT_FOUND":
        return {"error_code": "TX_NOT_FOUND", "message": "Không tìm thấy giao dịch."}
    if case.get("tx_error") == "NOT_OWNER":
        return {"error_code": "NOT_OWNER", "message": "Bạn không có quyền truy cập dữ liệu này."}
    return {
        "tx_id": "GD-SWEEP",
        "status": case["tx_status"],
        "amount": TX_AMOUNT,
        "currency": "VND",
        "owner_id": "cus_882",
        "counterparty_id": "cus_910",
        "merchant_id": "m_772",
        "reference_code": "REF-SWEEP",
        "money_deducted": case["money_deducted"],
        "created_at": TX_CREATED_AT,
    }


def _fraud_info(case: dict[str, Any]) -> dict[str, Any]:
    fraud_flag, risk_score = case["fraud"]
    return {"fraud_flag": fraud_flag, "risk_score": risk_score, "reasons": []}


def _partner_info(case: dict[str, Any]) -> dict[str, Any]:
    outcome = case["partner"]
    if outcome == "__timeout__":
        return {
            "error_code": "PARTNER_TIMEOUT",
            "message": "Ngân hàng đối tác không phản hồi trong thời gian cho phép.",
        }
    return {
        "partner_status": outcome,
        "eta_hours": 6 if outcome == "delayed" else None,
        "partner_reference": "BANK-REF-SWEEP",
    }


def _duplicate_info(case: dict[str, Any]) -> dict[str, Any]:
    outcome = case["duplicate"]
    if outcome == "none":
        return {
            "duplicate_confirmed": False,
            "matched_tx_id": None,
            "duplicate_amount": 0,
            "source": None,
        }
    return {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-SWEEP-DUP",
        "duplicate_amount": DUPLICATE_AMOUNT,
        "source": outcome,
        "time_gap_seconds": 8,
    }


def _form_data(case: dict[str, Any]) -> dict[str, Any]:
    form_data: dict[str, Any] = {"otp_verified": True}
    if case.get("has_account", True):
        form_data["account_id"] = "acc_882"
    if case["category"] == "hoan_tien":
        if case["merchant_type"] != "__missing__":
            form_data["merchant_type"] = case["merchant_type"]
        if case["service_delivered"] != "__missing__":
            form_data["service_delivered"] = case["service_delivered"]
    return form_data


# --------------------------------------------------------------------------
# Sinh tổ hợp — mỗi bảng quét đủ những fact mà chính nó đọc
# --------------------------------------------------------------------------


def _base_case(category: str) -> dict[str, Any]:
    return {
        "category": category,
        "tx_status": "SUCCESS",
        "money_deducted": True,
        "fraud": FRAUD_SIGNALS[0],
        "partner": "on_time",
        "duplicate": "none",
        "has_account": True,
        "merchant_type": "hoc_phi",
        "service_delivered": False,
    }


def iter_cases(category: str) -> list[dict[str, Any]]:
    """Tích Descartes đầy đủ trên đúng những fact mà bảng của category đọc."""
    cases: list[dict[str, Any]] = []

    if category == "chuyen_nham":
        grid = itertools.product(TX_STATUSES, MONEY_DEDUCTED, FRAUD_SIGNALS)
        for tx_status, money_deducted, fraud in grid:
            case = _base_case(category)
            case.update(tx_status=tx_status, money_deducted=money_deducted, fraud=fraud)
            cases.append(case)

    elif category == "tien_chua_ve":
        grid = itertools.product(TX_STATUSES, MONEY_DEDUCTED, FRAUD_SIGNALS, PARTNER_OUTCOMES)
        for tx_status, money_deducted, fraud, partner in grid:
            case = _base_case(category)
            case.update(
                tx_status=tx_status,
                money_deducted=money_deducted,
                fraud=fraud,
                partner=partner,
            )
            cases.append(case)

    elif category == "tru_tien_hai_lan":
        grid = itertools.product(
            TX_STATUSES,
            MONEY_DEDUCTED,
            FRAUD_SIGNALS,
            DUPLICATE_OUTCOMES,
            ACCOUNT_PRESENCE,
        )
        for tx_status, money_deducted, fraud, duplicate, has_account in grid:
            case = _base_case(category)
            case.update(
                tx_status=tx_status,
                money_deducted=money_deducted,
                fraud=fraud,
                duplicate=duplicate,
                has_account=has_account,
            )
            cases.append(case)

    elif category == "hoan_tien":
        grid = itertools.product(
            TX_STATUSES,
            MONEY_DEDUCTED,
            FRAUD_SIGNALS,
            MERCHANT_TYPES,
            SERVICE_DELIVERED,
        )
        for tx_status, money_deducted, fraud, merchant_type, service_delivered in grid:
            case = _base_case(category)
            case.update(
                tx_status=tx_status,
                money_deducted=money_deducted,
                fraud=fraud,
                merchant_type=merchant_type,
                service_delivered=service_delivered,
            )
            cases.append(case)

    else:
        raise ValueError(f"Category ngoài từ vựng: {category}")

    return cases


def iter_pre_matrix_cases() -> list[dict[str, Any]]:
    """Các đường đi *trước* interpreter: lỗi tool và reason_code=khac."""
    cases: list[dict[str, Any]] = []
    for category in ("chuyen_nham", "tien_chua_ve", "tru_tien_hai_lan", "hoan_tien"):
        for tx_error in ("TX_NOT_FOUND", "NOT_OWNER"):
            case = _base_case(category)
            case["tx_error"] = tx_error
            cases.append(case)
        case = _base_case(category)
        case["reason_code"] = "khac"
        cases.append(case)

    case = _base_case("chuyen_nham")
    case["category"] = "category_khong_hop_le"
    cases.append(case)
    return cases


def case_key(case: dict[str, Any]) -> str:
    """Khóa ổn định để đối chiếu từng ca với ảnh chụp."""
    parts = [
        case["category"],
        case.get("tx_error") or case["tx_status"],
        f"md={case['money_deducted']}",
        f"fraud={case['fraud'][0]}",
        f"partner={case['partner']}",
        f"dup={case['duplicate']}",
        f"acct={case['has_account']}",
        f"mt={case['merchant_type']}",
        f"sd={case['service_delivered']}",
    ]
    if case.get("reason_code"):
        parts.append(f"reason={case['reason_code']}")
    return "|".join(str(part) for part in parts)


# --------------------------------------------------------------------------
# Chạy một ca và chuẩn hóa kết quả quan sát được
# --------------------------------------------------------------------------


def _normalize_log(entry: dict[str, Any]) -> list[Any]:
    if "to_state" in entry:
        return ["transition", entry.get("from_state"), entry.get("to_state"), entry.get("reason")]
    summary = _PROPOSAL_ID.sub("RP-######", str(entry.get("output_summary", "")))
    return ["event", entry.get("action"), entry.get("tool_name"), summary]


def _normalize_proposal(proposal: dict[str, Any] | None) -> dict[str, Any] | None:
    if proposal is None:
        return None
    return {
        "option": proposal.get("option"),
        "amount": proposal.get("amount"),
        "clause_code": proposal.get("clause_code"),
        "risk_score": proposal.get("risk_score"),
        "fraud_flag": proposal.get("fraud_flag"),
        "status": proposal.get("status"),
        "evidence": list(proposal.get("evidence") or []),
        "txn_snapshot": proposal.get("txn_snapshot"),
    }


async def run_case(case: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Chạy một tổ hợp fact qua engine và trả về hành vi đã chuẩn hóa."""
    escalations: list[str] = []

    monkeypatch.setattr(decision_nodes, "log_activity", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        decision_nodes,
        "fetch_transaction_status",
        lambda tx_id, user_id: _tx_info(case),
    )
    monkeypatch.setattr(
        decision_nodes,
        "fetch_transaction_history",
        lambda account_id, time_range, user_id: {"transactions": []},
    )
    monkeypatch.setattr(
        decision_nodes,
        "fetch_duplicate_transaction",
        lambda tx_id, user_id: _duplicate_info(case),
    )
    monkeypatch.setattr(
        decision_nodes,
        "fetch_partner_bank_status",
        lambda tx_id, user_id: _partner_info(case),
    )
    monkeypatch.setattr(
        decision_nodes,
        "fetch_fraud_signal",
        lambda tx_id, user_id: _fraud_info(case),
    )

    def _escalate(ticket_id: str, reason: str) -> dict[str, Any]:
        escalations.append(reason)
        return {"ticket_id": ticket_id, "state": TicketState.ESCALATED_FRAUD.value}

    monkeypatch.setattr(decision_nodes, "fetch_human_escalation", _escalate)

    state: dict[str, Any] = {
        "ticket_id": "TCK-SWEEP",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "tx_id": "GD-SWEEP",
        "category": case["category"],
        "form_data": _form_data(case),
        "state": TicketState.INVESTIGATING.value,
        "activity_logs": [],
    }
    if case.get("has_account", True):
        state["account_id"] = "acc_882"
    if case.get("reason_code"):
        state["reason_code"] = case["reason_code"]

    try:
        state["workflow_version_id"] = "WF-000001"
        result = await investigate_and_classify_node(state)
    except Exception as exc:  # noqa: BLE001 — ngoại lệ cũng là hành vi phải giữ
        return {"exception": f"{type(exc).__name__}: {exc}"}

    return {
        "exception": None,
        "classification": result.get("classification"),
        "clause_code": result.get("clause_code"),
        "state": result.get("state"),
        "hitl_required": result.get("hitl_required"),
        "evidence": list(result.get("evidence") or []),
        "error": result.get("error"),
        "sla_deadline_set": result.get("sla_deadline") is not None,
        "proposal": _normalize_proposal(result.get("proposal")),
        "escalations": escalations,
        "logs": [_normalize_log(entry) for entry in result.get("activity_logs", [])],
    }


def load_golden() -> dict[str, Any]:
    if not GOLDEN_FILE.exists():  # pragma: no cover - chỉ xảy ra khi mất ảnh chụp
        raise AssertionError(
            f"Thiếu ảnh chụp hành vi v1: {GOLDEN_FILE}. Ảnh chụp này là cổng nghiệm thu, không sinh lại từ engine hiện tại."
        )
    with GOLDEN_FILE.open(encoding="utf-8") as golden_file:
        payload = json.load(golden_file)
    return payload["cases"]


async def _assert_matches_golden(cases: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    golden = load_golden()
    mismatches: list[str] = []
    missing: list[str] = []

    for case in cases:
        key = case_key(case)
        expected = golden.get(key)
        if expected is None:
            missing.append(key)
            continue
        actual = await run_case(case, monkeypatch)
        if actual != expected:
            differing = sorted(
                {field for field in set(expected) | set(actual) if expected.get(field) != actual.get(field)}
            )
            mismatches.append(
                f"\n  ca: {key}\n    lệch ở: {differing}\n    v1 : {json.dumps({k: expected.get(k) for k in differing}, ensure_ascii=False)}\n    nay: {json.dumps({k: actual.get(k) for k in differing}, ensure_ascii=False)}"
            )

    assert not missing, f"{len(missing)} ca không có trong ảnh chụp v1: {missing[:5]}"
    assert not mismatches, f"{len(mismatches)}/{len(cases)} ca lệch khỏi hành vi v1:{''.join(mismatches[:10])}"


@pytest.mark.asyncio
async def test_bang_a_chuyen_nham_tuong_duong_v1(monkeypatch):
    """Bảng A: mọi tổ hợp (tx_status × money_deducted × fraud_flag) giữ nguyên hành vi."""
    await _assert_matches_golden(iter_cases("chuyen_nham"), monkeypatch)


@pytest.mark.asyncio
async def test_bang_b_tien_chua_ve_tuong_duong_v1(monkeypatch):
    """Bảng B: thêm trục partner_status, kể cả PARTNER_TIMEOUT được coi là delayed."""
    await _assert_matches_golden(iter_cases("tien_chua_ve"), monkeypatch)


@pytest.mark.asyncio
async def test_bang_c_tru_tien_hai_lan_tuong_duong_v1(monkeypatch):
    """Bảng C: thêm trục duplicate/source và việc có hay không account_id để tra history."""
    await _assert_matches_golden(iter_cases("tru_tien_hai_lan"), monkeypatch)


@pytest.mark.asyncio
async def test_bang_d_hoan_tien_tuong_duong_v1(monkeypatch):
    """Bảng D: thêm trục merchant_type × service_delivered, gồm cả ca thiếu và sai kiểu."""
    await _assert_matches_golden(iter_cases("hoan_tien"), monkeypatch)


@pytest.mark.asyncio
async def test_duong_di_truoc_interpreter_tuong_duong_v1(monkeypatch):
    """Lỗi tool, reason_code=khac và category lạ không đi qua bảng rule nào."""
    await _assert_matches_golden(iter_pre_matrix_cases(), monkeypatch)


def test_anh_chup_phu_het_moi_to_hop_sinh_duoc():
    """Ảnh chụp phải phủ đúng tập ca sinh ra — không thừa, không thiếu."""
    generated = {
        case_key(case)
        for category in ("chuyen_nham", "tien_chua_ve", "tru_tien_hai_lan", "hoan_tien")
        for case in iter_cases(category)
    }
    generated |= {case_key(case) for case in iter_pre_matrix_cases()}

    assert set(load_golden()) == generated

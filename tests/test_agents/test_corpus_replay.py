"""Replay corpus: mỗi rule một ca, chạy lại `fact_dict` đã ghi ra đúng outcome đã ghi.

Bốn ràng buộc của `docs/04-kiem-thu/02-du-lieu-kiem-thu-va-quy-uoc.md` §6, và đây là chỗ
kiểm chúng:

* Replay dùng **`fact_dict` đã ghi**, không gọi lại tool. Gọi lại tool cho ra
  dữ liệu hôm nay chứ không phải dữ liệu lúc xử lý, và diff sẽ lẫn hai nguyên
  nhân với nhau.
* Replay **không ghi gì** vào DB nghiệp vụ.
* Cùng `(version_id, fact_dict)` luôn cho cùng outcome.
* Corpus lưu riêng, không xóa theo vòng đời ticket.

Corpus dựng lại bằng `.venv/bin/python scripts/build_corpus.py`.
"""

import json
from pathlib import Path

import pytest

from src.agents.facts import LazyFacts
from src.agents.interpreter import evaluate, get_workflow

CORPUS_FILE = Path(__file__).resolve().parents[2] / "data" / "corpus" / "r2_decision_corpus.json"


def _load_corpus() -> dict:
    with CORPUS_FILE.open(encoding="utf-8") as corpus_file:
        return json.load(corpus_file)


CORPUS = _load_corpus()
CASES = CORPUS["cases"]


def _replay(case: dict):
    """Chạy lại một ca chỉ từ những gì đã ghi. Không tool, không DB, không now()."""
    workflow = get_workflow(case["workflow_version_id"])
    return evaluate(workflow, case["category"], LazyFacts(dict(case["fact_dict"])))


def test_corpus_co_du_mot_ca_cho_moi_rule():
    """Sửa một rule mà không ca nào chạm nhánh đó thì diff vô nghĩa."""
    workflow = get_workflow(CORPUS["workflow_version_id"])
    all_rules = {rule.rule_id for rules in workflow.rules_by_category.values() for rule in rules}

    assert {case["rule_id"] for case in CASES} == all_rules


def test_moi_ca_co_decision_trace_day_du():
    for case in CASES:
        assert case["workflow_version_id"], case["case_id"]
        assert case["rule_id"], case["case_id"]
        assert case["fact_dict"], case["case_id"]
        assert case["outcome"], case["case_id"]


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_replay_ra_dung_ket_qua_da_ghi(case):
    outcome = _replay(case)
    recorded = case["outcome"]

    assert outcome.rule_id == recorded["rule_id"]
    assert outcome.classification == recorded["classification"]
    assert outcome.clause_code == recorded["clause_code"]
    assert outcome.target_state == recorded["target_state"]
    assert outcome.creates_proposal == recorded["creates_proposal"]
    assert outcome.hitl_required == recorded["hitl_required"]
    assert list(outcome.evidence) == recorded["evidence"]
    assert outcome.option == recorded["option"]
    assert outcome.amount_source == recorded["amount_source"]
    assert outcome.amount == recorded["amount"]


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_replay_khop_voi_ket_qua_engine_da_quan_sat(case):
    """Outcome của interpreter phải khớp cả với thứ node đã thực sự đặt lên ticket."""
    outcome = _replay(case)
    observed = case["observed"]

    assert outcome.classification == observed["classification"]
    assert outcome.clause_code == observed["clause_code"]
    assert outcome.target_state == observed["state"]
    assert outcome.hitl_required == observed["hitl_required"]
    assert list(outcome.evidence) == observed["evidence"]
    assert outcome.creates_proposal == observed["creates_proposal"]


def test_replay_tat_dinh_chay_hai_lan_ra_mot_ket_qua():
    for case in CASES:
        assert _replay(case) == _replay(case), case["case_id"]


def test_replay_khong_goi_lai_tool(monkeypatch):
    """Fact đã ghi là đủ. Một lời gọi tool lúc replay là một lỗi, không phải tối ưu."""
    from src.agents.nodes import decision_nodes

    def _explode(*args, **kwargs):
        raise AssertionError("Replay không được gọi tool")

    for name in (
        "fetch_transaction_status",
        "fetch_transaction_history",
        "fetch_duplicate_transaction",
        "fetch_partner_bank_status",
        "fetch_fraud_signal",
    ):
        monkeypatch.setattr(decision_nodes, name, _explode)

    for case in CASES:
        _replay(case)


def test_replay_khong_ghi_gi_vao_db(monkeypatch):
    """Mô phỏng không được để lại dấu vết trong ticket thật."""
    from src.services import db

    def _explode(*args, **kwargs):
        raise AssertionError("Replay không được mở session DB")

    monkeypatch.setattr(db, "SessionLocal", _explode)

    for case in CASES:
        _replay(case)


def test_ca_tao_proposal_deu_co_amount_tu_fact():
    """`amount_source` chỉ trỏ tới tên fact, và số tiền phải lấy đúng từ fact đó."""
    for case in CASES:
        outcome = _replay(case)
        if not outcome.creates_proposal:
            continue
        source = {"tx.amount": "amount"}.get(outcome.amount_source, outcome.amount_source)
        assert source in case["fact_dict"], case["case_id"]
        assert outcome.amount == case["fact_dict"][source], case["case_id"]


def test_bang_a_khong_bao_gio_tao_proposal():
    """Kể cả khi có `fraud_flag`. Giữ nguyên hành vi v1."""
    for case in CASES:
        if case["category"] != "chuyen_nham":
            continue
        assert _replay(case).creates_proposal is False, case["case_id"]

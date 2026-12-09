"""Kiểm thử đánh giá độ chính xác của NLU service trên corpus 126 ca — Role 1 (Huy).

Đặc tả: `docs/03-ky-thuat/03-ai-rag-va-quan-sat.md` §1.3 và `docs/03-ky-thuat/03-ai-rag-va-quan-sat.md`.
Ngưỡng đạt: >= 85% đúng category, phân tách theo độ khó (easy, medium, hard).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from src.agents.facts import FACT_DOMAINS
from src.services.intake_schema_service import allowed_reason_codes
from src.services.nlu_service import (
    classify_complaint_text,
    get_behavioral_description,
)

CORPUS_PATH = Path(__file__).resolve().parents[2] / "data" / "corpus" / "r1_nlu_corpus.json"


@pytest.fixture(scope="module")
def corpus_data() -> dict:
    assert CORPUS_PATH.exists(), f"Không tìm thấy {CORPUS_PATH}"
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def test_nlu_corpus_category_accuracy_threshold(corpus_data: dict):
    """Đánh giá accuracy toàn bộ corpus >= 85% và kiểm tra theo từng difficulty."""
    cases = corpus_data["cases"]
    total = len(cases)
    assert total >= 120

    correct_cat = 0
    diff_counts = Counter()
    diff_correct = Counter()

    valid_categories = set(FACT_DOMAINS["category"] or ())

    for case in cases:
        text = case["text"]
        expected_cat = case["expected_category"]
        diff = case.get("difficulty", "medium")

        pred = classify_complaint_text(text)

        # Output category bắt buộc thuộc FACT_DOMAINS["category"]
        assert pred.category in valid_categories
        # Output reason_code bắt buộc hợp lệ trong intake_schema
        assert pred.reason_code in allowed_reason_codes(pred.category)
        # Output confidence trong khoảng [0, 1]
        assert 0.0 <= pred.confidence <= 1.0
        # Evidence span có cấu trúc [start, end]
        assert len(pred.evidence_span) == 2
        assert 0 <= pred.evidence_span[0] <= pred.evidence_span[1] <= len(text)

        diff_counts[diff] += 1
        if pred.category == expected_cat:
            correct_cat += 1
            diff_correct[diff] += 1

    overall_accuracy = (correct_cat / total) * 100
    assert overall_accuracy >= 85.0, f"Accuracy tổng {overall_accuracy:.2f}% < 85.0%"

    for diff in ["easy", "medium", "hard"]:
        acc = (diff_correct[diff] / diff_counts[diff]) * 100
        assert acc >= 80.0, f"Accuracy mức {diff} {acc:.2f}% < 80.0%"


def test_nlu_behavioral_description():
    """Agent chốt lại bằng mô tả hành vi thay vì thuật ngữ kỹ thuật (ADR-007)."""
    desc_nham = get_behavioral_description("chuyen_nham", "wrong_recipient_number")
    assert "nhập nhầm số tài khoản" in desc_nham or "chuyển nhầm" in desc_nham
    assert "chuyen_nham" not in desc_nham

    desc_treo = get_behavioral_description("tien_chua_ve", "processing_too_long")
    assert "treo hoặc xử lý quá lâu" in desc_treo
    assert "tien_chua_ve" not in desc_treo


def test_nlu_empty_and_vague_input():
    """Input rỗng hoặc quá mơ hồ trả confidence thấp để agent xử lý."""
    res_empty = classify_complaint_text("")
    assert res_empty.category in FACT_DOMAINS["category"]
    assert res_empty.confidence <= 0.3

    res_vague = classify_complaint_text("Alo")
    assert res_vague.category in FACT_DOMAINS["category"]

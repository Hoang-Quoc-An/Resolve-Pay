"""Corpus đánh giá NLU phải luôn khớp `intake_schema` của bản workflow đang ACTIVE.

Corpus là dữ liệu ship kèm, không phải tệp tạm. Quản lý thêm/bớt category qua UI
ở v2 thì corpus có thể lệch mà không ai biết — cho tới lúc chạy đánh giá và thấy
một con số accuracy vô nghĩa. Test này là chỗ phát hiện sớm.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from src.agents.facts import FACT_DOMAINS
from src.services.intake_schema_service import allowed_reason_codes

CORPUS = Path("data/corpus/r1_nlu_corpus.json")
MIN_CASES = 120  # ngưỡng PRD v3 §7 đặt ra để con số accuracy có nghĩa


@pytest.fixture(scope="module")
def corpus() -> dict:
    return json.loads(CORPUS.read_text(encoding="utf-8"))


def test_corpus_du_quy_mo(corpus):
    assert corpus["case_count"] == len(corpus["cases"])
    assert corpus["case_count"] >= MIN_CASES, f"Corpus {corpus['case_count']} ca, dưới ngưỡng {MIN_CASES} của PRD v3"


def test_moi_category_thuoc_tu_vung_dong(corpus):
    valid = set(FACT_DOMAINS["category"] or ())
    for case in corpus["cases"]:
        assert case["expected_category"] in valid, (
            f"{case['case_id']}: category `{case['expected_category']}` ngoài từ vựng đóng"
        )


def test_moi_reason_code_hop_le_voi_category(corpus):
    for case in corpus["cases"]:
        allowed = allowed_reason_codes(case["expected_category"])
        assert case["expected_reason_code"] in allowed, (
            f"{case['case_id']}: reason_code `{case['expected_reason_code']}` "
            f"không thuộc category `{case['expected_category']}`"
        )


def test_khong_co_cau_trung(corpus):
    seen: dict[str, str] = {}
    for case in corpus["cases"]:
        key = case["text"].strip().lower()
        assert key not in seen, f"{case['case_id']} trùng câu với {seen[key]}"
        seen[key] = case["case_id"]


def test_do_dai_cau_khong_vuot_gioi_han_truong_note(corpus):
    """Mô tả tự do vào hệ thống qua `ComplaintCreateRequest.note`, tối đa 500 ký tự."""
    for case in corpus["cases"]:
        assert len(case["text"]) <= 500, f"{case['case_id']}: {len(case['text'])} ký tự"


def test_ca_kho_phai_giai_thich_vi_sao_kho(corpus):
    """Không có lời giải thích thì 'hard' chỉ là cảm tính của người gán nhãn."""
    for case in corpus["cases"]:
        if case["difficulty"] == "hard":
            assert case["note"].strip(), f"{case['case_id']}: ca hard thiếu note"


def test_phu_du_bon_category_va_ba_muc_do_kho(corpus):
    by_cat = Counter(c["expected_category"] for c in corpus["cases"])
    assert set(by_cat) == set(FACT_DOMAINS["category"] or ()), "Thiếu category trong corpus"
    assert min(by_cat.values()) >= 20, f"Category ít ca nhất chỉ có {min(by_cat.values())}: {dict(by_cat)}"

    by_diff = Counter(c["difficulty"] for c in corpus["cases"])
    assert set(by_diff) == {"easy", "medium", "hard"}
    assert by_diff["hard"] >= 20, f"Chỉ {by_diff['hard']} ca khó — accuracy tổng sẽ che mất điểm yếu thật của mô hình"

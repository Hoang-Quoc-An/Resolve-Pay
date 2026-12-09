#!/usr/bin/env python3
"""Script đánh giá NLU phân loại trên corpus `data/corpus/r1_nlu_corpus.json` — Role 1 (Huy).

Ngưỡng đạt PRD: >= 85% đúng category.
Báo cáo phải tách theo difficulty (easy, medium, hard) và theo category.
"""

from __future__ import annotations

import io
import json
import sys
from collections import Counter
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.services.nlu_service import classify_complaint_text


def run_evaluation(corpus_path: Path | None = None) -> int:
    path = corpus_path or (ROOT / "data" / "corpus" / "r1_nlu_corpus.json")
    if not path.exists():
        print(f"❌ Không tìm thấy corpus tại {path}", file=sys.stderr)
        return 1

    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])

    total_cases = len(cases)
    if total_cases == 0:
        print("❌ Corpus rỗng", file=sys.stderr)
        return 1

    correct_cat = 0
    correct_reason = 0

    diff_counts = Counter()
    diff_correct = Counter()

    cat_counts = Counter()
    cat_correct = Counter()

    mismatches = []

    for case in cases:
        case_id = case["case_id"]
        text = case["text"]
        expected_cat = case["expected_category"]
        expected_reason = case["expected_reason_code"]
        diff = case.get("difficulty", "medium")

        pred = classify_complaint_text(text)

        cat_match = pred.category == expected_cat
        reason_match = pred.reason_code == expected_reason

        diff_counts[diff] += 1
        cat_counts[expected_cat] += 1

        if cat_match:
            correct_cat += 1
            diff_correct[diff] += 1
            cat_correct[expected_cat] += 1
        else:
            mismatches.append((case_id, text, expected_cat, pred.category, diff))

        if reason_match:
            correct_reason += 1

    cat_accuracy = (correct_cat / total_cases) * 100
    reason_accuracy = (correct_reason / total_cases) * 100

    print("=" * 65)
    print(f"   BÁO CÁO ĐÁNH GIÁ NLU CLASSIFICATION (Tổng: {total_cases} ca)")
    print("=" * 65)
    print(f"🎯 Độ chính xác Category  : {cat_accuracy:.2f}% ({correct_cat}/{total_cases})")
    print(f"🔍 Độ chính xác ReasonCode: {reason_accuracy:.2f}% ({correct_reason}/{total_cases})")
    print("-" * 65)
    print("📊 Độ chính xác theo mức độ khó (Difficulty):")
    for diff in ["easy", "medium", "hard"]:
        total_d = diff_counts[diff]
        corr_d = diff_correct[diff]
        acc_d = (corr_d / total_d * 100) if total_d > 0 else 0
        print(f"   - {diff.upper():<6}: {acc_d:6.2f}% ({corr_d:>2}/{total_d:>2})")

    print("-" * 65)
    print("📂 Độ chính xác theo Category:")
    for cat in ["chuyen_nham", "tien_chua_ve", "tru_tien_hai_lan", "hoan_tien"]:
        total_c = cat_counts[cat]
        corr_c = cat_correct[cat]
        acc_c = (corr_c / total_c * 100) if total_c > 0 else 0
        print(f"   - {cat:<18}: {acc_c:6.2f}% ({corr_c:>2}/{total_c:>2})")

    if mismatches:
        print("-" * 65)
        print(f"⚠️  Các ca lệch ({len(mismatches)} ca):")
        for cid, txt, exp, got, diff in mismatches:
            print(f"   [{cid}] ({diff}) Expected: {exp} | Predicted: {got}")
            print(f"         \"{txt[:75]}...\"")

    print("=" * 65)

    if cat_accuracy >= 85.0:
        print(f"✅ ĐẠT NGƯỠNG PRD: {cat_accuracy:.2f}% >= 85.0%")
        return 0
    else:
        print(f"❌ CHƯA ĐẠT NGƯỠNG PRD: {cat_accuracy:.2f}% < 85.0%", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(run_evaluation())

"""Script đánh giá Benchmark NLU tự động trên bộ 126 ca Gold Labels (data/corpus/r1_nlu_corpus.json).

Đo lường:
- Accuracy tổng (Mục tiêu G10: >= 85%)
- Accuracy theo từng Category (chuyen_nham, tien_chua_ve, tru_tien_hai_lan, hoan_tien)
- Accuracy theo độ khó (easy, medium, hard)
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.services.nlu_service import classify_customer_note  # noqa: E402

CORPUS_PATH = ROOT / "data" / "corpus" / "r1_nlu_corpus.json"


def evaluate_nlu_corpus() -> dict:
    if not CORPUS_PATH.exists():
        print(f"❌ File corpus {CORPUS_PATH} không tồn tại!", file=sys.stderr)
        return {}

    with open(CORPUS_PATH, encoding="utf-8") as f:
        corpus = json.load(f)

    cases = corpus.get("cases", [])
    total_cases = len(cases)
    if total_cases == 0:
        print("❌ Corpus rỗng!", file=sys.stderr)
        return {}

    correct_total = 0
    correct_by_cat = defaultdict(int)
    total_by_cat = defaultdict(int)
    correct_by_diff = defaultdict(int)
    total_by_diff = defaultdict(int)

    mismatches = []

    for case in cases:
        text = case["text"]
        expected_cat = case["expected_category"]
        diff = case["difficulty"]

        total_by_cat[expected_cat] += 1
        total_by_diff[diff] += 1

        res = classify_customer_note(text)
        predicted_cat = res.category

        if predicted_cat == expected_cat:
            correct_total += 1
            correct_by_cat[expected_cat] += 1
            correct_by_diff[diff] += 1
        else:
            mismatches.append({
                "case_id": case["case_id"],
                "text": text,
                "expected": expected_cat,
                "predicted": predicted_cat,
                "difficulty": diff,
            })

    overall_accuracy = (correct_total / total_cases) * 100.0

    print("==========================================================", flush=True)
    print("📊 BÁO CÁO ĐÁNH GIÁ NLU BENCHMARK EVALUATION (126 CASES)", flush=True)
    print("==========================================================", flush=True)
    print(f"🎯 Accuracy Tổng: {overall_accuracy:.2f}% ({correct_total}/{total_cases})", flush=True)
    print("\n--- Accuracy theo Danh mục (Category) ---", flush=True)
    for cat, total in total_by_cat.items():
        correct = correct_by_cat[cat]
        acc = (correct / total) * 100.0 if total > 0 else 0.0
        print(f"  • {cat:<20}: {acc:6.2f}% ({correct}/{total})", flush=True)

    print("\n--- Accuracy theo Độ khó (Difficulty) ---", flush=True)
    for diff in ["easy", "medium", "hard"]:
        total = total_by_diff[diff]
        correct = correct_by_diff[diff]
        acc = (correct / total) * 100.0 if total > 0 else 0.0
        print(f"  • {diff:<10}: {acc:6.2f}% ({correct}/{total})", flush=True)

    if mismatches:
        print(f"\n⚠️  {len(mismatches)} ca đoán sai (Mismatches sample):", flush=True)
        for m in mismatches[:5]:
            print(f"  [{m['case_id']}] [{m['difficulty']}] \"{m['text'][:40]}...\" -> Kỳ vọng: {m['expected']}, Thực tế: {m['predicted']}", flush=True)

    print("==========================================================", flush=True)
    return {
        "overall_accuracy": overall_accuracy,
        "correct": correct_total,
        "total": total_cases,
    }


if __name__ == "__main__":
    evaluate_nlu_corpus()

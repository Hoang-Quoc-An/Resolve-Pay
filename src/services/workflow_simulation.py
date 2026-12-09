"""Mô phỏng bộ rule trên corpus và dựng diff cho người ký.

Đặc tả: `docs/04-kiem-thu/02-du-lieu-kiem-thu-va-quy-uoc.md`.

Không có màn này thì không ai dám bấm nút kích hoạt, và cả cơ chế governance
thành đồ trang trí.

Bốn ràng buộc kỹ thuật của §6, và chúng định hình toàn bộ module này:

* Replay dùng **`fact_dict` đã ghi**, không gọi lại tool. Gọi lại tool cho ra
  dữ liệu hôm nay chứ không phải dữ liệu lúc xử lý — diff sẽ lẫn hai nguyên
  nhân với nhau và không ai đọc ra được điều gì.
* Replay **không ghi gì** vào DB nghiệp vụ. Mô phỏng không được để lại dấu vết
  trong ticket thật.
* Cùng `(version_id, fact_dict)` luôn cho cùng outcome.
* Corpus lưu riêng, không xóa theo vòng đời ticket.

Đây trông giống vi phạm ranh giới "không Role nào đọc ngược audit log để ra
quyết định", nhưng không phải: nó **không ra quyết định nghiệp vụ**, nó dựng
báo cáo cho người quyết định.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from src.agents.facts import LazyFacts
from src.agents.interpreter import NoMatchingRuleError, Outcome, WorkflowVersion, _build_version, evaluate

CORPUS_FILE: Final = Path(__file__).resolve().parents[2] / "data" / "corpus" / "r2_decision_corpus.json"


class ChangeSeverity(StrEnum):
    """Mức cảnh báo của một thay đổi. Đỏ lên đầu — người duyệt có vài phút."""

    RED = "red"
    ORANGE = "orange"
    GREY = "grey"


#: Thứ tự sắp xếp báo cáo.
_SEVERITY_ORDER: Final = {ChangeSeverity.RED: 0, ChangeSeverity.ORANGE: 1, ChangeSeverity.GREY: 2}


@dataclass(frozen=True)
class CaseChange:
    """Một ca đổi kết quả giữa hai bản."""

    case_id: str
    category: str
    severity: ChangeSeverity
    label: str
    before_rule_id: str
    after_rule_id: str
    before_state: str
    after_state: str
    amount_delta: Decimal = Decimal(0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "category": self.category,
            "severity": self.severity.value,
            "label": self.label,
            "before_rule_id": self.before_rule_id,
            "after_rule_id": self.after_rule_id,
            "before_state": self.before_state,
            "after_state": self.after_state,
            "amount_delta": float(self.amount_delta),
        }


@dataclass(frozen=True)
class RuleCoverage:
    """Độ phủ corpus của một rule — chỉ số quan trọng hơn số lượng ca."""

    rule_id: str
    hit_count: int
    total_cases: int
    modified: bool = False

    @property
    def uncovered(self) -> bool:
        """Rule đã sửa mà không ca nào chạm tới.

        Kết quả "0 thay đổi" trên một rule không được phủ trông y hệt "thay đổi
        an toàn". Đây là chỗ hiểu nhầm nguy hiểm nhất của cả cơ chế.
        """
        return self.modified and self.hit_count == 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "hit_count": self.hit_count,
            "total_cases": self.total_cases,
            "modified": self.modified,
            "uncovered": self.uncovered,
        }


@dataclass(frozen=True)
class SimulationReport:
    baseline_semver: str
    candidate_semver: str
    total_cases: int
    unchanged: int
    changes: tuple[CaseChange, ...] = ()
    coverage: tuple[RuleCoverage, ...] = ()
    errors: tuple[str, ...] = ()
    modified_rule_ids: tuple[str, ...] = ()

    @property
    def has_blocking_flags(self) -> bool:
        """Có thay đổi mức đỏ, hoặc có rule đã sửa mà độ phủ bằng 0."""
        return any(change.severity is ChangeSeverity.RED for change in self.changes) or any(
            item.uncovered for item in self.coverage
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "baseline_semver": self.baseline_semver,
            "candidate_semver": self.candidate_semver,
            "total_cases": self.total_cases,
            "unchanged": self.unchanged,
            "changed": len(self.changes),
            "has_blocking_flags": self.has_blocking_flags,
            "modified_rule_ids": list(self.modified_rule_ids),
            "changes": [change.as_dict() for change in self.changes],
            "coverage": [item.as_dict() for item in self.coverage],
            "errors": list(self.errors),
        }


@dataclass
class _Corpus:
    cases: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.cases)


def load_corpus(path: Path = CORPUS_FILE) -> _Corpus:
    """Nạp corpus replay. Corpus lưu riêng, không xóa theo vòng đời ticket."""
    if not path.exists():
        return _Corpus([])
    with path.open(encoding="utf-8") as corpus_file:
        return _Corpus(json.load(corpus_file).get("cases", []))


def _replay(workflow: WorkflowVersion, case: Mapping[str, Any]) -> Outcome | None:
    """Chạy lại một ca **chỉ từ fact đã ghi**. Không tool, không DB, không now()."""
    try:
        return evaluate(workflow, str(case["category"]), LazyFacts(dict(case["fact_dict"])))
    except (NoMatchingRuleError, KeyError):
        return None


def _classify_change(before: Mapping[str, Any], after: Outcome) -> tuple[ChangeSeverity, str] | None:
    """Phân loại một thay đổi theo bảng mức cảnh báo của §5."""
    before_proposal = bool(before.get("creates_proposal"))
    if before_proposal != after.creates_proposal:
        if after.creates_proposal:
            return ChangeSeverity.RED, "Từ không tạo đề xuất thành có tạo đề xuất (tăng chi tiền)"
        return ChangeSeverity.RED, "Từ có tạo đề xuất thành không tạo đề xuất (có thể từ chối khách sai)"

    if before.get("target_state") != after.target_state:
        return ChangeSeverity.RED, "Đổi trạng thái đích của nhánh xử lý"

    if before.get("hitl_required") and not after.hitl_required:
        return ChangeSeverity.RED, "Bỏ yêu cầu duyệt của người (giảm mức kiểm soát)"
    if not before.get("hitl_required") and after.hitl_required:
        return ChangeSeverity.ORANGE, "Thêm yêu cầu duyệt của người"

    if before.get("clause_code") != after.clause_code:
        return ChangeSeverity.GREY, f"Đổi căn cứ chính sách: {before.get('clause_code')} → {after.clause_code}"
    if before.get("classification") != after.classification:
        return ChangeSeverity.GREY, f"Đổi phân loại: {before.get('classification')} → {after.classification}"
    return None


def _modified_rule_ids(baseline: WorkflowVersion, candidate: WorkflowVersion) -> tuple[str, ...]:
    """Rule nào khác nhau giữa hai bản: sửa, thêm, hoặc gỡ."""

    def flatten(version: WorkflowVersion) -> dict[str, tuple[Any, ...]]:
        return {
            rule.rule_id: (
                rule.category,
                rule.priority,
                json.dumps(rule.when, sort_keys=True, ensure_ascii=False),
                json.dumps(rule.then, sort_keys=True, ensure_ascii=False),
            )
            for rules in version.rules_by_category.values()
            for rule in rules
        }

    before, after = flatten(baseline), flatten(candidate)
    changed = {rule_id for rule_id in before.keys() | after.keys() if before.get(rule_id) != after.get(rule_id)}
    return tuple(sorted(changed))


def simulate(
    baseline: WorkflowVersion,
    candidate: WorkflowVersion,
    *,
    corpus: _Corpus | None = None,
) -> SimulationReport:
    """Replay corpus qua hai bản và dựng báo cáo diff."""
    corpus = corpus if corpus is not None else load_corpus()
    modified = _modified_rule_ids(baseline, candidate)

    changes: list[CaseChange] = []
    errors: list[str] = []
    hits: dict[str, int] = {}
    unchanged = 0

    for case in corpus.cases:
        baseline_outcome = _replay(baseline, case)
        candidate_outcome = _replay(candidate, case)
        if baseline_outcome is None or candidate_outcome is None:
            errors.append(f"{case.get('case_id')}: không replay được trên một trong hai bản")
            continue

        hits[baseline_outcome.rule_id] = hits.get(baseline_outcome.rule_id, 0) + 1

        before = {
            "creates_proposal": baseline_outcome.creates_proposal,
            "target_state": baseline_outcome.target_state,
            "hitl_required": baseline_outcome.hitl_required,
            "clause_code": baseline_outcome.clause_code,
            "classification": baseline_outcome.classification,
        }
        verdict = _classify_change(before, candidate_outcome)
        if verdict is None:
            unchanged += 1
            continue

        severity, label = verdict
        before_amount = Decimal(str(baseline_outcome.amount or 0))
        after_amount = Decimal(str(candidate_outcome.amount or 0))
        changes.append(
            CaseChange(
                case_id=str(case.get("case_id")),
                category=str(case.get("category")),
                severity=severity,
                label=label,
                before_rule_id=baseline_outcome.rule_id,
                after_rule_id=candidate_outcome.rule_id,
                before_state=baseline_outcome.target_state,
                after_state=candidate_outcome.target_state,
                amount_delta=after_amount - before_amount,
            )
        )

    coverage = tuple(
        RuleCoverage(
            rule_id=rule.rule_id,
            hit_count=hits.get(rule.rule_id, 0),
            total_cases=corpus.total,
            modified=rule.rule_id in modified,
        )
        for rules in candidate.rules_by_category.values()
        for rule in rules
    )

    changes.sort(key=lambda change: (_SEVERITY_ORDER[change.severity], change.case_id))
    return SimulationReport(
        baseline_semver=baseline.semver,
        candidate_semver=candidate.semver,
        total_cases=corpus.total,
        unchanged=unchanged,
        changes=tuple(changes),
        coverage=coverage,
        errors=tuple(errors),
        modified_rule_ids=modified,
    )


def simulate_payload(baseline: WorkflowVersion, candidate_payload: Mapping[str, Any]) -> SimulationReport:
    """Mô phỏng một bộ rule chưa lưu thành version."""
    return simulate(baseline, _build_version(candidate_payload))


def format_report(report: SimulationReport) -> str:
    """Bản in cho người đọc — hình dạng ở §5 của doc corpus."""
    lines = [
        f"Version {report.baseline_semver} → {report.candidate_semver} (draft)",
        f"{report.total_cases} ca replay · {report.unchanged} giữ nguyên · {len(report.changes)} đổi kết quả",
        "",
    ]
    marks = {ChangeSeverity.RED: "⚠ ", ChangeSeverity.ORANGE: "! ", ChangeSeverity.GREY: "  "}
    for change in report.changes:
        lines.append(f"{marks[change.severity]}{change.case_id:10s} {change.label}")
    if report.changes:
        lines.append("")

    covered = [item for item in report.coverage if item.modified]
    if covered:
        summary = " · ".join(
            f"{item.rule_id} {item.hit_count}/{item.total_cases}{' ⚠' if item.uncovered else ''}" for item in covered
        )
        lines.append(f"Độ phủ các rule đã sửa: {summary}")
    return "\n".join(lines)

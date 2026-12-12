"""Validator bộ rule — 7 quy tắc của `docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §5.

Chạy **lúc lưu draft**. Không pass thì không lưu được — không phải cảnh báo
rồi cho qua. Mỗi phát hiện gắn với đúng `rule_id` để màn W2 chỉ được vào dòng
sai thay vì báo "bộ rule không hợp lệ".

Quy tắc 4 (rule chết) kiểm được là nhờ từ vựng fact đóng: tập giá trị của mỗi
fact hữu hạn và biết trước, nên duyệt hết tổ hợp là việc làm được chứ không
phải bài toán thỏa mãn tổng quát.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from src.agents.facts import FACT_DOMAINS
from src.agents.interpreter import AMOUNT_SOURCE_ALIASES, VALID_OPTIONS, Rule, _matches
from src.agents.state import TicketState
from src.services.state_machine import VALID_TRANSITIONS

#: Engine đánh giá rule khi ticket đang ở `INVESTIGATING`, nên tính hợp lệ của
#: chuyển tiếp phải đo từ đúng state đó.
EVALUATION_STATE: Final = TicketState.INVESTIGATING

#: Giá trị đại diện cho fact số. Đủ để phát hiện điều kiện không bao giờ thỏa
#: mà không phải giải bất phương trình.
NUMERIC_SAMPLES: Final[tuple[int, ...]] = (0, 1, 200_000, 500_000, 5_000_000, 5_000_001, 100_000_000)


@dataclass(frozen=True)
class ValidationFinding:
    """Một lỗi cấu hình, gắn với dòng rule sinh ra nó."""

    validator_rule: int
    message: str
    rule_id: str | None = None
    category: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "validator_rule": self.validator_rule,
            "rule_id": self.rule_id,
            "category": self.category,
            "message": self.message,
        }


#: Giá trị đại diện cho "mọi thứ khác" ở fact có miền mở. Không có nó thì
#: catch-all của một category trông như rule chết.
OTHER_VALUE: Final = "__ngoai_danh_muc__"


def _domain_for(fact_name: str, rules: Sequence[Rule]) -> tuple[Any, ...]:
    """Tập giá trị cần thử cho một fact.

    Fact có miền đóng thì dùng nguyên miền đó. Fact miền mở (`merchant_type`,
    `reason_code`…) thì suy từ chính những giá trị mà rule so sánh tới, cộng
    một giá trị đại diện cho phần còn lại — đó mới là thứ catch-all bắt.
    """
    domain = FACT_DOMAINS.get(fact_name)
    if domain:
        return domain

    literals: list[Any] = []
    needs_numeric = False
    for rule in rules:
        expected = rule.when.get(fact_name)
        if expected is None:
            continue
        if isinstance(expected, Mapping):
            needs_numeric = True
        elif expected not in literals:
            literals.append(expected)

    if needs_numeric:
        return tuple(literals) + NUMERIC_SAMPLES
    return tuple(literals) + (OTHER_VALUE,)


def _assignments(rules: Sequence[Rule]) -> list[dict[str, Any]]:
    """Mọi tổ hợp giá trị của những fact mà nhóm rule này thật sự đọc."""
    referenced = sorted({fact for rule in rules for fact in rule.when})
    if not referenced:
        return [{}]
    domains = [_domain_for(fact, rules) for fact in referenced]
    return [dict(zip(referenced, combo)) for combo in itertools.product(*domains)]


def _satisfies(rule: Rule, assignment: Mapping[str, Any]) -> bool:
    return all(_matches(assignment.get(fact), expected) for fact, expected in rule.when.items())


def _parse_rules(payload: Mapping[str, Any]) -> tuple[list[Rule], list[ValidationFinding]]:
    rules: list[Rule] = []
    findings: list[ValidationFinding] = []
    seen: set[str] = set()

    for index, raw in enumerate(payload.get("rules", {}).get("decision_rules", []) or []):
        rule_id = str(raw.get("rule_id") or f"(dòng {index + 1})")
        if rule_id in seen:
            findings.append(ValidationFinding(3, f"`rule_id` trùng: {rule_id}", rule_id))
            continue
        seen.add(rule_id)
        rules.append(
            Rule(
                rule_id=rule_id,
                category=str(raw.get("category") or ""),
                priority=int(raw.get("priority") or 0),
                when=dict(raw.get("when") or {}),
                then=dict(raw.get("then") or {}),
            )
        )
    return rules, findings


# --------------------------------------------------------------------------
# 7 quy tắc
# --------------------------------------------------------------------------


def _check_clause_codes(rules: Sequence[Rule]) -> list[ValidationFinding]:
    """1 — mọi rule có `clause_code`, và mã đó tồn tại trong policy registry."""
    from src.services.policy_service import get_policy_registry

    known = {policy.clause_code for policy in get_policy_registry()}
    findings = []
    for rule in rules:
        clause_code = rule.then.get("clause_code")
        if not clause_code:
            findings.append(ValidationFinding(1, "Nhánh không có căn cứ chính sách", rule.rule_id, rule.category))
        elif clause_code not in known:
            findings.append(
                ValidationFinding(
                    1, f"`clause_code` không có trong danh mục chính sách: {clause_code}", rule.rule_id, rule.category
                )
            )
    return findings


def _check_catch_all(by_category: Mapping[str, list[Rule]]) -> list[ValidationFinding]:
    """2 — mỗi category đúng một catch-all, và nó phải xét sau cùng."""
    findings = []
    for category, rules in by_category.items():
        catch_all = [rule for rule in rules if not rule.when]
        if len(catch_all) != 1:
            findings.append(
                ValidationFinding(
                    2,
                    f"Phải có đúng một quy tắc mặc định (bắt phần còn lại), đang có {len(catch_all)}: "
                    f"{[rule.rule_id for rule in catch_all] or 'không có'}. "
                    "Thiếu quy tắc mặc định thì yêu cầu rơi ra ngoài mọi nhánh và treo vô hạn",
                    None,
                    category,
                )
            )
            continue
        last = max(rules, key=lambda rule: rule.priority)
        if last.rule_id != catch_all[0].rule_id:
            findings.append(
                ValidationFinding(
                    2,
                    f"Quy tắc mặc định `{catch_all[0].rule_id}` phải có `priority` lớn nhất, đang bị `{last.rule_id}` xét sau",
                    catch_all[0].rule_id,
                    category,
                )
            )
    return findings


def _check_priority_overlap(by_category: Mapping[str, list[Rule]]) -> list[ValidationFinding]:
    """3 — không hai rule cùng category thỏa được đồng thời mà cùng `priority`."""
    findings = []
    for category, rules in by_category.items():
        assignments = _assignments(rules)
        for left, right in itertools.combinations(rules, 2):
            if left.priority != right.priority:
                continue
            if any(_satisfies(left, item) and _satisfies(right, item) for item in assignments):
                findings.append(
                    ValidationFinding(
                        3,
                        f"`{left.rule_id}` và `{right.rule_id}` cùng `priority` {left.priority} và thỏa được "
                        "đồng thời — kết quả sẽ phụ thuộc thứ tự đọc tệp cấu hình",
                        left.rule_id,
                        category,
                    )
                )
    return findings


def _check_dead_rules(by_category: Mapping[str, list[Rule]]) -> list[ValidationFinding]:
    """4 — rule không bao giờ chạy: điều kiện vô nghiệm, hoặc bị rule trên che hết."""
    findings = []
    for category, rules in by_category.items():
        assignments = _assignments(rules)
        ordered = sorted(rules, key=lambda rule: rule.priority)
        for position, rule in enumerate(ordered):
            reachable = [item for item in assignments if _satisfies(rule, item)]
            if not reachable:
                findings.append(
                    ValidationFinding(
                        4,
                        "Điều kiện không bao giờ thỏa được với tập giá trị hợp lệ của fact",
                        rule.rule_id,
                        category,
                    )
                )
                continue
            earlier = ordered[:position]
            if earlier and all(any(_satisfies(other, item) for other in earlier) for item in reachable):
                findings.append(
                    ValidationFinding(
                        4,
                        "Quy tắc bị các quy tắc ưu tiên cao hơn che hết — người viết tưởng nó đang chạy nhưng không",
                        rule.rule_id,
                        category,
                    )
                )
    return findings


def _check_target_states(rules: Sequence[Rule]) -> list[ValidationFinding]:
    """5 — `target_state` thuộc tập trạng thái và chuyển tiếp từ INVESTIGATING hợp lệ."""
    allowed = VALID_TRANSITIONS.get(EVALUATION_STATE, [])
    findings = []
    for rule in rules:
        target = rule.then.get("target_state")
        if not target:
            findings.append(ValidationFinding(5, "Thiếu `target_state`", rule.rule_id, rule.category))
            continue
        try:
            state = TicketState(target)
        except ValueError:
            findings.append(
                ValidationFinding(
                    5, f"`target_state` không thuộc tập trạng thái hợp lệ: {target}", rule.rule_id, rule.category
                )
            )
            continue
        if state not in allowed:
            findings.append(
                ValidationFinding(
                    5,
                    f"Chuyển tiếp {EVALUATION_STATE.value} → {state.value} không hợp lệ theo máy trạng thái",
                    rule.rule_id,
                    rule.category,
                )
            )
    return findings


def _check_proposal_contract(rules: Sequence[Rule]) -> list[ValidationFinding]:
    """6 — `creates_proposal` kéo theo `hitl_required` và một `option` hợp lệ."""
    findings = []
    for rule in rules:
        if not rule.then.get("creates_proposal"):
            continue
        if rule.then.get("hitl_required") is False:
            findings.append(
                ValidationFinding(
                    6,
                    "`creates_proposal` luôn kéo theo `hitl_required` — không có đường ghi đè",
                    rule.rule_id,
                    rule.category,
                )
            )
        option = rule.then.get("option")
        if option not in VALID_OPTIONS:
            findings.append(
                ValidationFinding(
                    6,
                    f"`option` không hợp lệ khi tạo đề xuất: {option or 'thiếu'}",
                    rule.rule_id,
                    rule.category,
                )
            )
    return findings


def _check_amount_source(rules: Sequence[Rule]) -> list[ValidationFinding]:
    """7 — `amount_source` là tên fact, không phải hằng số hay biểu thức."""
    findings = []
    for rule in rules:
        if not rule.then.get("creates_proposal"):
            continue
        raw = rule.then.get("amount_source")
        resolved = AMOUNT_SOURCE_ALIASES.get(str(raw), raw)
        if resolved not in FACT_DOMAINS:
            findings.append(
                ValidationFinding(
                    7,
                    f"`amount_source` phải là tên fact, nhận được {raw!r}. "
                    "Cho phép biểu thức ở đây là mở đường cho `amount * 0.8` lọt vào một quy tắc",
                    rule.rule_id,
                    rule.category,
                )
            )
    return findings


def validate_workflow(payload: Mapping[str, Any]) -> list[ValidationFinding]:
    """Chạy đủ 7 quy tắc. Danh sách rỗng nghĩa là lưu được."""
    rules, findings = _parse_rules(payload)
    if not rules:
        return [*findings, ValidationFinding(2, "Bộ quy tắc rỗng: không nhóm nào có nhánh nào")]

    by_category: dict[str, list[Rule]] = {}
    for rule in rules:
        by_category.setdefault(rule.category, []).append(rule)

    findings.extend(_check_clause_codes(rules))
    findings.extend(_check_catch_all(by_category))
    findings.extend(_check_priority_overlap(by_category))
    findings.extend(_check_dead_rules(by_category))
    findings.extend(_check_target_states(rules))
    findings.extend(_check_proposal_contract(rules))
    findings.extend(_check_amount_source(rules))
    return sorted(findings, key=lambda finding: (finding.validator_rule, finding.rule_id or ""))

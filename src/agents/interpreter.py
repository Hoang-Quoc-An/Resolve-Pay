"""Interpreter đọc rule — vế phải của workflow-as-data.

Hợp đồng: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §6.

    fact_dict ─→ interpreter(workflow_version, category, facts) ─→ outcome

Bốn ràng buộc, không có ngoại lệ:

* **Tất định** — cùng `(version, facts)` luôn cho cùng outcome. Không LLM,
  không `now()`, không random.
* **Không tác dụng phụ** — không ghi DB, không gọi tool. Node LangGraph mới là
  nơi gọi tool và ghi.
* **Không đệ quy, không vòng lặp** — duyệt rule theo `priority`, dừng ở rule
  đầu tiên khớp.
* **`amount_source` chỉ trỏ tới tên fact** — chặn ngay lúc nạp, không phải lúc
  chạy. Cho phép biểu thức ở đây là mở đường cho `amount * 0.8` lọt vào một
  rule mà không ai để ý (§3).

Nguồn rule hiện là file seed của `workflow_version 1.0.0`. Khi registry của R4
lên, chỉ `load_workflow_version` đổi chỗ đọc — hàm `evaluate` không đổi.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import yaml

from src.agents.facts import FACT_DOMAINS

WORKFLOW_VERSION_DIR: Final = Path(__file__).resolve().parents[2] / "data" / "workflow_versions"
ACTIVE_WORKFLOW_SEMVER: Final = "1.0.0"

#: `tx.amount` là cách viết của §3; fact thật tên là `amount`.
AMOUNT_SOURCE_ALIASES: Final[dict[str, str]] = {"tx.amount": "amount"}

VALID_OPTIONS: Final[frozenset[str]] = frozenset(
    {"rollback_ky_thuat", "hoan_tien_giao_dich_trung", "hoan_tien_dich_vu_loi"}
)

_PLACEHOLDER: Final = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
_NUMERIC_OPERATORS: Final = ("gte", "lte", "gt", "lt")


class WorkflowDefinitionError(ValueError):
    """Bộ rule không hợp lệ. Không nạp được thì không chạy — không cảnh báo suông."""


class NoMatchingRuleError(LookupError):
    """Không rule nào khớp. Chỉ xảy ra khi category thiếu catch-all."""


@dataclass(frozen=True)
class Outcome:
    """Vế phải của một rule sau khi đã áp fact — §3."""

    rule_id: str
    classification: str
    clause_code: str
    target_state: str
    creates_proposal: bool
    hitl_required: bool
    reason: str
    evidence: tuple[str, ...] = ()
    option: str | None = None
    amount_source: str | None = None
    amount: Any = None
    escalate_reason: str | None = None
    sla_days: int | None = None

    def as_trace(self) -> dict[str, Any]:
        """Dạng ghi vào `decision_trace` — đủ để replay lại quyết định."""
        return {
            "rule_id": self.rule_id,
            "classification": self.classification,
            "clause_code": self.clause_code,
            "target_state": self.target_state,
            "creates_proposal": self.creates_proposal,
            "hitl_required": self.hitl_required,
            "evidence": list(self.evidence),
            "option": self.option,
            "amount_source": self.amount_source,
            "amount": self.amount,
            "escalate_reason": self.escalate_reason,
            "sla_days": self.sla_days,
        }


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: str
    priority: int
    when: dict[str, Any] = field(default_factory=dict)
    then: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkflowVersion:
    version_id: str
    semver: str
    status: str
    rules_by_category: dict[str, tuple[Rule, ...]]
    #: Schema form tiếp nhận. Mở cùng lúc với rule: ma trận thành dữ liệu mà
    #: form vẫn cứng thì quản lý thêm được nhánh mới nhưng khách không có cách
    #: nào chọn vào nhánh đó.
    intake_schema: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------
# Nạp và kiểm bộ rule
# --------------------------------------------------------------------------


def _validate_rule(rule: Rule) -> None:
    then = rule.then
    for required in ("classification", "clause_code", "target_state", "reason"):
        if not then.get(required):
            raise WorkflowDefinitionError(f"{rule.rule_id}: thiếu `{required}`")

    for fact_name in rule.when:
        if fact_name not in FACT_DOMAINS:
            raise WorkflowDefinitionError(f"{rule.rule_id}: `{fact_name}` ngoài từ vựng fact")

    if then.get("creates_proposal"):
        # Quy tắc validator 6 — `creates_proposal` không có đường tắt tới thực thi.
        if then.get("option") not in VALID_OPTIONS:
            raise WorkflowDefinitionError(f"{rule.rule_id}: `option` không hợp lệ khi tạo proposal")
        source = AMOUNT_SOURCE_ALIASES.get(then.get("amount_source"), then.get("amount_source"))
        # Quy tắc validator 7 — số tiền không được do rule sinh ra.
        if source not in FACT_DOMAINS:
            raise WorkflowDefinitionError(
                f"{rule.rule_id}: `amount_source` phải là tên fact, nhận được {then.get('amount_source')!r}"
            )
        if then.get("hitl_required") is False:
            raise WorkflowDefinitionError(f"{rule.rule_id}: `creates_proposal` luôn kéo theo `hitl_required`")


def _build_version(payload: Mapping[str, Any]) -> WorkflowVersion:
    rules_by_category: dict[str, list[Rule]] = {}
    seen_ids: set[str] = set()

    for raw in payload.get("rules", {}).get("decision_rules", []):
        rule = Rule(
            rule_id=str(raw["rule_id"]),
            category=str(raw["category"]),
            priority=int(raw["priority"]),
            when=dict(raw.get("when") or {}),
            then=dict(raw.get("then") or {}),
        )
        if rule.rule_id in seen_ids:
            raise WorkflowDefinitionError(f"`rule_id` trùng: {rule.rule_id}")
        seen_ids.add(rule.rule_id)
        _validate_rule(rule)
        rules_by_category.setdefault(rule.category, []).append(rule)

    ordered: dict[str, tuple[Rule, ...]] = {}
    for category, rules in rules_by_category.items():
        rules.sort(key=lambda item: item.priority)
        priorities = [rule.priority for rule in rules]
        if len(set(priorities)) != len(priorities):
            # Quy tắc validator 3 — kết quả không được phụ thuộc thứ tự đọc file.
            raise WorkflowDefinitionError(f"{category}: hai rule cùng `priority`")
        catch_all = [rule.rule_id for rule in rules if not rule.when]
        # Quy tắc validator 2 — thiếu catch-all thì ticket treo vô hạn.
        if len(catch_all) != 1:
            raise WorkflowDefinitionError(f"{category}: phải có đúng một rule catch-all, đang có {catch_all}")
        if rules[-1].when:
            raise WorkflowDefinitionError(f"{category}: catch-all phải có `priority` lớn nhất")
        ordered[category] = tuple(rules)

    return WorkflowVersion(
        version_id=str(payload["version_id"]),
        semver=str(payload["semver"]),
        status=str(payload["status"]),
        rules_by_category=ordered,
        intake_schema=dict(payload.get("rules", {}).get("intake_schema") or {}),
    )


@lru_cache(maxsize=16)
def _parse_workflow_file(path: Path, mtime_ns: int) -> WorkflowVersion:
    """Phân tích một file rule. Cache theo `mtime_ns` nên file đổi là cache hết hiệu lực."""
    del mtime_ns  # chỉ đóng vai khóa cache
    with path.open(encoding="utf-8") as version_file:
        payload = yaml.safe_load(version_file)
    return _build_version(payload)


def load_workflow_version(semver: str = ACTIVE_WORKFLOW_SEMVER) -> WorkflowVersion:
    """Nạp một bản workflow từ seed registry.

    Khóa cache gồm `mtime` của file, nên **sửa rule là có hiệu lực ngay** ở lần
    gọi kế tiếp — không restart, không deploy. Đó là cả điểm của việc chuyển
    quy trình từ mã sang dữ liệu; cache theo tên file sẽ lặng lẽ lấy mất nó.

    Khi registry của R4 lên thì chỗ đọc đổi sang DB, `evaluate` không đổi.
    """
    path = WORKFLOW_VERSION_DIR / f"{semver}.yaml"
    if not path.exists():
        raise WorkflowDefinitionError(f"Không tìm thấy workflow version {semver}: {path}")
    return _parse_workflow_file(path, path.stat().st_mtime_ns)


def available_workflow_versions() -> tuple[WorkflowVersion, ...]:
    """Mọi bản workflow nạp được, sắp theo `semver`."""
    versions = [load_workflow_version(path.stem) for path in sorted(WORKFLOW_VERSION_DIR.glob("*.yaml"))]
    return tuple(sorted(versions, key=lambda version: version.semver))


def invalidate_workflow_cache() -> None:
    """Xóa cache phân tích file rule.

    Khóa cache đã gồm `mtime` nên bình thường không cần gọi. Hàm này dành cho
    lúc registry vừa ghi đè một bản: gọi tường minh thì không phải tin vào độ
    phân giải mtime của hệ tập tin.
    """
    _parse_workflow_file.cache_clear()


def get_active_workflow() -> WorkflowVersion:
    """Bản đang `ACTIVE`.

    Tra theo `status` chứ không theo một semver cố định: kích hoạt một bản mới
    là đổi `status` trong registry, và nếu hàm này vẫn trỏ vào semver seed thì
    nút kích hoạt bấm xong chẳng đổi gì — đúng kiểu hỏng im lặng mà cả cơ chế
    governance sinh ra để tránh.

    Tối đa một bản `ACTIVE` tại một thời điểm. Không có bản nào thì rơi về bản
    seed để hệ chạy được từ một repo mới clone.
    """
    active = [version for version in available_workflow_versions() if version.status == "ACTIVE"]
    if len(active) > 1:
        raise WorkflowDefinitionError("Có nhiều hơn một bản ACTIVE: " + ", ".join(version.semver for version in active))
    if active:
        return active[0]
    return load_workflow_version(ACTIVE_WORKFLOW_SEMVER)


def get_workflow(version_id: str | None) -> WorkflowVersion:
    """Tra một bản theo `version_id`; `None` nghĩa là bản `ACTIVE`.

    Ticket giữ `workflow_version_id` đã gán lúc tiếp nhận và engine tra theo
    đúng bản đó — [ADR-004](docs/01-nen-tang/02-kien-truc-va-quyet-dinh.md).
    Một ticket đi qua `AWAITING_PARTNER` có SLA 30 ngày làm việc; trong 30
    ngày đó workflow gần như chắc chắn đổi ít nhất một lần, và nếu tra động
    thì cùng một hồ sơ sẽ có `classification` phân loại bằng rule cũ nằm cạnh
    `clause_code` của rule mới.
    """
    if version_id is None:
        return get_active_workflow()
    matches = [version for version in available_workflow_versions() if version.version_id == version_id]
    if len(matches) > 1:
        # Hai bản cùng `version_id` nghĩa là ticket không truy được về đúng bộ
        # rule đã áp cho nó — chặn cứng thay vì im lặng chọn bản đầu tiên. Cùng
        # logic policy resolver dùng cho `clause_code` chồng hiệu lực.
        raise WorkflowDefinitionError(
            f"`version_id` {version_id} trùng ở nhiều bản: " + ", ".join(item.semver for item in matches)
        )
    if matches:
        return matches[0]
    raise WorkflowDefinitionError(f"Không tìm thấy workflow version: {version_id}")


# --------------------------------------------------------------------------
# Khớp điều kiện
# --------------------------------------------------------------------------


def _matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, Mapping):
        for operator, operand in expected.items():
            if operator not in _NUMERIC_OPERATORS:
                raise WorkflowDefinitionError(f"Toán tử không hợp lệ: {operator}")
            if actual is None:
                return False
            if operator == "gte" and not actual >= operand:
                return False
            if operator == "lte" and not actual <= operand:
                return False
            if operator == "gt" and not actual > operand:
                return False
            if operator == "lt" and not actual < operand:
                return False
        return True
    if isinstance(expected, bool):
        # `True` không được khớp với `1`: v1 so bằng `is`, giữ nguyên độ chặt đó.
        return actual is expected
    return bool(actual == expected)


def _rule_matches(rule: Rule, facts: Mapping[str, Any]) -> bool:
    """Các cặp khóa–giá trị nối bằng AND, dừng ở điều kiện đầu tiên không khớp.

    Dừng sớm không chỉ để nhanh: nó quyết định tool nào được gọi. Đặt
    `tx_status` trước `fraud_flag` trong `when` nghĩa là nhánh không phải
    `SUCCESS` sẽ không gọi `check_fraud_signal` — đúng như v1.
    """
    return all(_matches(facts[fact_name], expected) for fact_name, expected in rule.when.items())


# --------------------------------------------------------------------------
# Dựng outcome
# --------------------------------------------------------------------------


def _render_value(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if value is None:
        return ""
    return str(value)


def _render_evidence(entries: Sequence[Any], facts: Mapping[str, Any]) -> tuple[str, ...]:
    """Dựng `evidence` từ fact. Không có biểu thức — chỉ thay chỗ `{fact_name}`.

    Một mục `optional` bị bỏ khi fact nó tham chiếu rỗng: `partner_reference`
    không phải lúc nào cũng có (ca `PARTNER_TIMEOUT`), và ghi
    `partner_reference_` cụt vào hồ sơ duyệt còn tệ hơn là không ghi.
    """
    rendered: list[str] = []
    for entry in entries:
        if isinstance(entry, Mapping):
            template = str(entry["template"])
            optional = bool(entry.get("optional"))
        else:
            template = str(entry)
            optional = False

        names = _PLACEHOLDER.findall(template)
        if optional and any(facts.get(name) in (None, "") for name in names):
            continue
        rendered.append(_PLACEHOLDER.sub(lambda match: _render_value(facts.get(match.group(1))), template))
    return tuple(rendered)


def _build_outcome(rule: Rule, facts: Mapping[str, Any]) -> Outcome:
    then = rule.then
    creates_proposal = bool(then.get("creates_proposal"))

    amount_source = then.get("amount_source")
    amount = None
    if creates_proposal:
        # `_validate_rule` đã chặn `amount_source` không phải tên fact lúc nạp,
        # nên tới đây nó chắc chắn tra được.
        resolved_source = str(AMOUNT_SOURCE_ALIASES.get(amount_source, amount_source))
        amount = facts[resolved_source]

    return Outcome(
        rule_id=rule.rule_id,
        classification=str(then["classification"]),
        clause_code=str(then["clause_code"]),
        target_state=str(then["target_state"]),
        creates_proposal=creates_proposal,
        # §3: `creates_proposal` suy ra `hitl_required`, không có đường ghi đè.
        hitl_required=creates_proposal or bool(then.get("hitl_required")),
        reason=str(then["reason"]),
        evidence=_render_evidence(then.get("evidence") or (), facts),
        option=then.get("option"),
        amount_source=amount_source,
        amount=amount,
        escalate_reason=then.get("escalate_reason"),
        sla_days=then.get("sla_days"),
    )


def evaluate(workflow: WorkflowVersion, category: str, facts: Mapping[str, Any]) -> Outcome:
    """Trả outcome của rule đầu tiên khớp trong category, theo `priority`."""
    rules = workflow.rules_by_category.get(category)
    if not rules:
        raise NoMatchingRuleError(f"Không có bộ rule cho category: {category}")

    for rule in rules:
        if _rule_matches(rule, facts):
            return _build_outcome(rule, facts)

    raise NoMatchingRuleError(f"{category}: không rule nào khớp")

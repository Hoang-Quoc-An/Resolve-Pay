"""Vòng đời bản workflow: soạn draft, mô phỏng, ký, kích hoạt, rollback.

Đặc tả: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md`.

Lớp này làm việc trên **chính file registry mà interpreter đọc**
(`data/workflow_versions/*.yaml`). Đó là điều kiện để nghiệm thu "đổi một rule
→ ticket mới đi theo rule mới, không restart, không deploy" có nghĩa: nếu
governance ghi vào một chỗ mà engine đọc chỗ khác thì cả cơ chế chỉ là trang trí.

Ba ràng buộc governance, và chúng là lý do module này tồn tại:

1. **Người soạn không tự kích hoạt được.** Người soạn ký được 1 phiếu, không
   được ký cả hai.
2. **Bản nháp không bao giờ tự kích hoạt.** Phải mô phỏng trước, phải đủ chữ ký.
3. **`note` bắt buộc ở mọi phiếu ký.** Sáu tháng sau, câu hỏi "sao lại đổi rule
   này" phải có câu trả lời tại chỗ.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import yaml

from src.agents.interpreter import (
    WORKFLOW_VERSION_DIR,
    WorkflowDefinitionError,
    _build_version,
    get_active_workflow,
    invalidate_workflow_cache,
    load_workflow_version,
)
from src.services.logging_service import log_activity
from src.services.workflow_simulation import SimulationReport, simulate
from src.services.workflow_validator import ValidationFinding, validate_workflow

DRAFT_STORE: Final = WORKFLOW_VERSION_DIR / "_drafts.json"

#: Ký kích hoạt cần 2 chữ ký khác người, ít nhất 1 là `staff_l4`. Rollback chỉ
#: cần 1 — bất đối xứng có chủ đích: quay về trạng thái đã từng chạy đúng là
#: hành động giảm rủi ro, đừng đặt rào cản ngang bằng hành động tăng rủi ro.
REQUIRED_SIGNATURES: Final = 2
REQUIRED_SENIOR_ROLE: Final = "staff_l4"


class WorkflowRegistryError(ValueError):
    """Lỗi vòng đời registry, kèm mã để tầng API ánh xạ sang HTTP."""

    def __init__(self, error_code: str, message: str, *, findings: list[ValidationFinding] | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.findings = findings or []


@dataclass
class Draft:
    semver: str
    payload: dict[str, Any]
    author_id: str
    created_at: str
    parent_semver: str
    simulation: dict[str, Any] | None = None
    signatures: list[dict[str, Any]] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "semver": self.semver,
            "payload": self.payload,
            "author_id": self.author_id,
            "created_at": self.created_at,
            "parent_semver": self.parent_semver,
            "simulation": self.simulation,
            "signatures": self.signatures or [],
            "status": self.status,
        }

    @property
    def status(self) -> str:
        if not self.simulation:
            return "DRAFT"
        return "PENDING_ACTIVATION" if self.signatures else "SIMULATED"


def _load_drafts() -> dict[str, Draft]:
    if not DRAFT_STORE.exists():
        return {}
    with DRAFT_STORE.open(encoding="utf-8") as store:
        raw = json.load(store)
    return {semver: Draft(**item) for semver, item in raw.items()}


def _save_drafts(drafts: dict[str, Draft]) -> None:
    DRAFT_STORE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        semver: {key: value for key, value in draft.as_dict().items() if key != "status"}
        for semver, draft in drafts.items()
    }
    with DRAFT_STORE.open("w", encoding="utf-8") as store:
        json.dump(payload, store, ensure_ascii=False, indent=2)
        store.write("\n")


def _version_files() -> list[Path]:
    return sorted(path for path in WORKFLOW_VERSION_DIR.glob("*.yaml"))


def list_versions() -> list[dict[str, Any]]:
    """Bản đã phát hành (W1). `ACTIVE` nổi lên đầu, lịch sử `ARCHIVED` bên dưới."""
    versions = []
    for path in _version_files():
        try:
            version = load_workflow_version(path.stem)
        except WorkflowDefinitionError:
            continue
        versions.append(
            {
                "version_id": version.version_id,
                "semver": version.semver,
                "status": version.status,
                "rule_count": sum(len(rules) for rules in version.rules_by_category.values()),
            }
        )
    versions.sort(key=lambda item: (item["status"] != "ACTIVE", item["semver"]))
    return versions


def get_rules(semver: str | None = None) -> dict[str, Any]:
    """Bộ rule của một bản, dạng thô để màn W2 dựng bảng quyết định."""
    target = semver or get_active_workflow().semver
    drafts = _load_drafts()
    if target in drafts:
        return drafts[target].payload
    path = WORKFLOW_VERSION_DIR / f"{target}.yaml"
    if not path.exists():
        raise WorkflowRegistryError("WORKFLOW_VERSION_NOT_FOUND", f"Không tìm thấy bản {target}")
    return dict(yaml.safe_load(path.read_text(encoding="utf-8")))


def create_draft(semver: str, author_id: str, *, parent_semver: str | None = None) -> Draft:
    """Luôn sao chép từ bản `ACTIVE`, không tạo từ số 0."""
    parent = parent_semver or get_active_workflow().semver
    if (WORKFLOW_VERSION_DIR / f"{semver}.yaml").exists():
        raise WorkflowRegistryError("SEMVER_ALREADY_PUBLISHED", f"Bản {semver} đã phát hành")

    payload = get_rules(parent)
    payload = dict(payload)
    payload["semver"] = semver
    payload["version_id"] = f"WF-{semver.replace('.', '')}"
    payload["status"] = "DRAFT"
    payload["parent_version_id"] = payload.get("version_id")

    drafts = _load_drafts()
    drafts[semver] = Draft(
        semver=semver,
        payload=payload,
        author_id=author_id,
        created_at=datetime.now(UTC).isoformat(),
        parent_semver=parent,
    )
    _save_drafts(drafts)
    log_activity(action="workflow_draft_created", actor=author_id, output_summary=f"semver={semver};parent={parent}")
    return drafts[semver]


def save_rules(semver: str, payload: dict[str, Any], author_id: str) -> Draft:
    """Lưu rule vào draft. Validator chạy mỗi lần lưu; không pass thì không lưu."""
    drafts = _load_drafts()
    if semver not in drafts:
        raise WorkflowRegistryError("DRAFT_NOT_FOUND", f"Không có bản nháp {semver}")

    version_id = str(payload.get("version_id") or "")
    if not version_id:
        raise WorkflowRegistryError("WORKFLOW_INVALID", "Bộ rule phải có `version_id`")
    for published in list_versions():
        if published["version_id"] == version_id and published["semver"] != semver:
            raise WorkflowRegistryError(
                "VERSION_ID_CONFLICT",
                f"`version_id` {version_id} đã thuộc bản {published['semver']}. "
                "Hai bản trùng mã thì ticket không truy được về đúng bộ rule đã áp cho nó",
            )
    if str(payload.get("semver") or "") != semver:
        raise WorkflowRegistryError("WORKFLOW_INVALID", f"`semver` trong nội dung phải là {semver}")

    findings = validate_workflow(payload)
    if findings:
        raise WorkflowRegistryError(
            "WORKFLOW_INVALID",
            f"{len(findings)} lỗi cấu hình, không lưu được",
            findings=findings,
        )
    # Chốt lại một lần nữa qua chính hàm nạp của interpreter: thứ lưu xuống phải
    # là thứ engine chạy được, không phải thứ chỉ hợp lệ về hình dạng.
    _build_version(payload)

    draft = drafts[semver]
    draft.payload = payload
    # Sửa rule làm mô phỏng và chữ ký cũ hết hiệu lực. Giữ lại là cho phép ký
    # vào một bản rồi đổi ruột sau lưng người ký.
    draft.simulation = None
    draft.signatures = []
    _save_drafts(drafts)
    log_activity(action="workflow_rules_saved", actor=author_id, output_summary=f"semver={semver}")
    return draft


def run_simulation(semver: str) -> SimulationReport:
    """Chạy mô phỏng và ghi kết quả vào draft. Bắt buộc trước khi xin kích hoạt."""
    drafts = _load_drafts()
    if semver not in drafts:
        raise WorkflowRegistryError("DRAFT_NOT_FOUND", f"Không có bản nháp {semver}")

    draft = drafts[semver]
    report = simulate(get_active_workflow(), _build_version(draft.payload))
    draft.simulation = report.as_dict()
    _save_drafts(drafts)
    log_activity(
        action="workflow_simulated",
        actor="SYSTEM",
        output_summary=f"semver={semver};changed={len(report.changes)};blocking={report.has_blocking_flags}",
    )
    return report


def sign(semver: str, approver_id: str, role: str, note: str) -> Draft:
    """Ký một phiếu kích hoạt.

    Đường W2 → W4 bắt buộc qua W3: chưa mô phỏng thì chưa ký được. Bấm duyệt
    được mà chưa xem diff thì cơ chế mô phỏng chỉ là trang trí.
    """
    drafts = _load_drafts()
    if semver not in drafts:
        raise WorkflowRegistryError("DRAFT_NOT_FOUND", f"Không có bản nháp {semver}")
    draft = drafts[semver]

    if not draft.simulation:
        raise WorkflowRegistryError("SIMULATION_REQUIRED", "Phải chạy mô phỏng trước khi xin kích hoạt")
    if not (note or "").strip():
        raise WorkflowRegistryError("NOTE_REQUIRED", "`note` bắt buộc ở mọi phiếu ký, không có ngoại lệ")

    signatures = list(draft.signatures or [])
    if any(item["approver_id"] == approver_id for item in signatures):
        raise WorkflowRegistryError(
            "DUAL_SIGNATURE_DIFFERENT_APPROVER_REQUIRED",
            "Cùng một người không ký được hai phiếu",
        )

    signatures.append(
        {
            "approver_id": approver_id,
            "role": role,
            "note": note.strip(),
            "signed_at": datetime.now(UTC).isoformat(),
        }
    )
    draft.signatures = signatures
    _save_drafts(drafts)
    log_activity(action="workflow_signed", actor=approver_id, output_summary=f"semver={semver};role={role}")
    return draft


def _check_activation_ready(draft: Draft) -> None:
    signatures = draft.signatures or []
    if not draft.simulation:
        raise WorkflowRegistryError("SIMULATION_REQUIRED", "Phải chạy mô phỏng trước khi kích hoạt")
    if len(signatures) < REQUIRED_SIGNATURES:
        raise WorkflowRegistryError(
            "INSUFFICIENT_SIGNATURES",
            f"Cần {REQUIRED_SIGNATURES} chữ ký của hai người khác nhau, đang có {len(signatures)}",
        )
    if not any(item["role"] == REQUIRED_SENIOR_ROLE for item in signatures):
        raise WorkflowRegistryError("MISSING_L4_SIGNATURE", f"Cần ít nhất một chữ ký {REQUIRED_SENIOR_ROLE}")
    if draft.simulation.get("has_blocking_flags") and not all(item["note"] for item in signatures):
        raise WorkflowRegistryError("NOTE_REQUIRED", "Có cờ chặn: mọi phiếu ký phải có `note` giải thích")


def activate(semver: str, actor_id: str) -> dict[str, Any]:
    """Kích hoạt: bản `ACTIVE` cũ chuyển `ARCHIVED` trong cùng một lượt ghi."""
    drafts = _load_drafts()
    if semver not in drafts:
        raise WorkflowRegistryError("DRAFT_NOT_FOUND", f"Không có bản nháp {semver}")
    draft = drafts[semver]
    _check_activation_ready(draft)

    previous = get_active_workflow()
    payload = dict(draft.payload)
    payload["status"] = "ACTIVE"
    payload["activated_at"] = datetime.now(UTC).isoformat()

    _write_version(semver, payload)
    _set_status(previous.semver, "ARCHIVED")

    del drafts[semver]
    _save_drafts(drafts)
    invalidate_workflow_cache()
    log_activity(
        action="workflow_activated",
        actor=actor_id,
        output_summary=f"semver={semver};previous={previous.semver}",
        workflow_version_id=payload.get("version_id"),
    )
    return {"semver": semver, "previous_semver": previous.semver, "status": "ACTIVE"}


def rollback(semver: str, actor_id: str, note: str) -> dict[str, Any]:
    """Quay về một bản đã từng `ACTIVE`. Một chữ ký là đủ, có chủ đích."""
    if not (note or "").strip():
        raise WorkflowRegistryError("NOTE_REQUIRED", "`note` bắt buộc khi rollback")
    path = WORKFLOW_VERSION_DIR / f"{semver}.yaml"
    if not path.exists():
        raise WorkflowRegistryError("TARGET_VERSION_NEVER_ACTIVE", f"Bản {semver} chưa từng phát hành")

    previous = get_active_workflow()
    if previous.semver == semver:
        raise WorkflowRegistryError("ALREADY_ACTIVE", f"Bản {semver} đang chạy")

    _set_status(previous.semver, "ARCHIVED")
    _set_status(semver, "ACTIVE")
    invalidate_workflow_cache()
    log_activity(
        action="workflow_rolled_back",
        actor=actor_id,
        output_summary=f"semver={semver};from={previous.semver};note={note.strip()}",
    )
    return {"semver": semver, "previous_semver": previous.semver, "status": "ACTIVE"}


def _write_version(semver: str, payload: dict[str, Any]) -> None:
    path = WORKFLOW_VERSION_DIR / f"{semver}.yaml"
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=200),
        encoding="utf-8",
    )


def _set_status(semver: str, status: str) -> None:
    """Đổi `status` bằng cách thay đúng một dòng, không dựng lại cả file.

    `yaml.safe_dump` sẽ xóa sạch chú thích. Bộ rule nền có phần giải thích vì
    sao mỗi nhánh được xếp ở thứ tự đó — mất nó là mất thứ giúp người sau đọc
    hiểu, chỉ để đổi một từ.
    """
    path = WORKFLOW_VERSION_DIR / f"{semver}.yaml"
    if not path.exists():
        return

    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("status:"):
            lines[index] = f"status: {status}"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return

    payload = yaml.safe_load("\n".join(lines))
    payload["status"] = status
    _write_version(semver, payload)


def list_drafts() -> list[dict[str, Any]]:
    return [draft.as_dict() for draft in sorted(_load_drafts().values(), key=lambda item: item.semver)]

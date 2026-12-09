"""Workflow Approval Service (Role 3).

Orchestrates the lifecycle of configurable workflow versions:
1. Submitting change requests (with dry-run guardrails)
2. Approving / Rejecting change requests (with 2 distinct signatures & segregation of duties)
3. Atomic activation (single active version per category, row-locking)
4. Break-glass rollback (reverting to previously active versions)
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

from fastapi import HTTPException

from src.middleware.rbac import (
    can_activate_workflow,
    can_approve_workflow,
    can_rollback_workflow,
    can_submit_workflow,
)
from src.models.approval import ApproverRole
from src.models.workflow import (
    WorkflowChangeRequest,
    WorkflowChangeRequestStatus,
    WorkflowVersionStatus,
)
from src.services.approval_service import get_approver
from src.services.logging_service import log_activity
from src.services.workflow_repository import (
    WorkflowRepository,
    invalidate_runtime_cache,
    workflow_repository,
)

logger = logging.getLogger(__name__)

BLOCKING_FLAGS = {"hitl_removed", "amount_changed", "uncovered", "error"}

_workflow_lock = threading.RLock()


class WorkflowApprovalService:
    """Service handling workflow version submission, approval, activation, and rollback."""

    def __init__(self, repo: WorkflowRepository = workflow_repository) -> None:
        self.repo = repo

    def submit_change_request(
        self,
        version_id: str,
        submitted_by: str,
        summary: str,
        natural_language_input: str | None = None,
        dryrun_report: dict[str, Any] | None = None,
        dryrun_blocking_flags: list[str] | None = None,
    ) -> WorkflowChangeRequest:
        """Submit a validated workflow version for human approval.

        Enforces prerequisite checks:
        1. Version exists.
        2. Version belongs to valid definition.
        3. Version is in DRY_RUN_DONE state.
        4. No blocking flags present in dry-run report.
        5. Submitter has proper role (workflow_editor, staff_l3, staff_l4).
        """
        with _workflow_lock:
            # 1. Version exists
            version = self.repo.get_version(version_id)
            if not version:
                raise HTTPException(status_code=404, detail="WORKFLOW_VERSION_NOT_FOUND")

            # 2. Version definition exists
            definition = self.repo.get_definition(version.workflow_id)
            if not definition:
                raise HTTPException(status_code=404, detail="WORKFLOW_DEFINITION_NOT_FOUND")

            # 3. Version must be in DRY_RUN_DONE state and have a dry-run report recorded
            if version.status != WorkflowVersionStatus.DRY_RUN_DONE:
                raise HTTPException(
                    status_code=409,
                    detail=f"INVALID_STATE: Version must be in DRY_RUN_DONE state to submit (currently {version.status})",
                )

            report = version.dry_run_report or dryrun_report
            if not report:
                raise HTTPException(
                    status_code=400,
                    detail="MISSING_PERSISTED_DRY_RUN_REPORT: Version must have a persisted dry-run report recorded before submission.",
                )

            if not version.dry_run_report and dryrun_report:
                self.repo.save_dry_run_result(
                    version_id=version_id,
                    report=dryrun_report,
                    blocking_flags=dryrun_blocking_flags or [],
                )
                version = self.repo.get_version(version_id) or version

            # 4. Check blocking flags from server-stored dry-run record
            flags = list(version.dry_run_blocking_flags or [])
            if (
                version.dry_run_report
                and isinstance(version.dry_run_report, dict)
                and "blocking_flags" in version.dry_run_report
            ):
                flags.extend(version.dry_run_report["blocking_flags"])
            if dryrun_blocking_flags:
                flags.extend(dryrun_blocking_flags)
            if dryrun_report and isinstance(dryrun_report, dict) and "blocking_flags" in dryrun_report:
                flags.extend(dryrun_report["blocking_flags"])

            found_blocking = [f for f in flags if f in BLOCKING_FLAGS]
            if found_blocking:
                log_activity(
                    action="workflow_blocking_flag",
                    actor=submitted_by,
                    input_data={"version_id": version_id, "blocking_flags": found_blocking},
                    output_summary=f"Submit blocked for version {version_id} due to red flags: {', '.join(found_blocking)}",
                    version_id=version_id,
                )
                raise HTTPException(
                    status_code=422,
                    detail=f"BLOCKING_FLAGS_PRESENT: Cannot submit version with red flags: {', '.join(found_blocking)}",
                )

            # 5. Check submitter role
            approver = get_approver(submitted_by)
            if not approver or not can_submit_workflow(approver.role):
                raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

            # 6. Create change request and transition version to AWAITING_SIGNATURES
            cr = self.repo.create_change_request(
                version_id=version_id,
                submitted_by=submitted_by,
                summary=summary,
                natural_language_input=natural_language_input,
            )

            # 7. Log audit event
            log_activity(
                action="workflow_submitted",
                actor=submitted_by,
                input_data={"version_id": version_id, "summary": summary},
                output_summary=f"Change request {cr.request_id} created for version {version_id}",
                version_id=version_id,
                request_id=cr.request_id,
            )

            return cr

    def approve_version(
        self,
        version_id: str,
        approver_id: str,
        decision: str = "APPROVE",
        note: str | None = None,
        has_orange_flags: bool = False,
    ) -> dict[str, Any]:
        """Sign approval or rejection for a workflow change request.

        Checks:
        1. Approver exists in approver table.
        2. Approver has permission (workflow_editor, staff_l4).
        3. Segregation of duties: Approver is not the author or submitter.
        4. Version is in AWAITING_SIGNATURES.
        5. Approver has not already signed.
        6. Note is required for staff_l4 or rejection.
        7. Orange flags require at least 1 staff_l4 signature.
        """
        with _workflow_lock:
            # 1. Approver exists
            approver = get_approver(approver_id)
            if not approver:
                raise HTTPException(status_code=404, detail="APPROVER_NOT_FOUND")

            # 2. Approver role permission
            if not can_approve_workflow(approver.role):
                raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

            # 3. Version & Change request exist and in AWAITING_SIGNATURES
            version = self.repo.get_version(version_id)
            if not version:
                raise HTTPException(status_code=404, detail="WORKFLOW_VERSION_NOT_FOUND")

            if version.status != WorkflowVersionStatus.AWAITING_SIGNATURES:
                raise HTTPException(
                    status_code=409,
                    detail=f"INVALID_STATE: Version is in {version.status}, not AWAITING_SIGNATURES",
                )

            cr = self.repo.get_active_change_request_by_version(version_id)
            if not cr:
                raise HTTPException(status_code=404, detail="ACTIVE_CHANGE_REQUEST_NOT_FOUND")

            # 4. Cannot approve own version
            if approver_id == version.authored_by or approver_id == cr.submitted_by:
                raise HTTPException(
                    status_code=403,
                    detail="CANNOT_APPROVE_OWN_VERSION: Author/submitter cannot sign their own change request",
                )

            # 5. Prevent duplicate signatures
            if self.repo.has_signed(cr.request_id, approver_id):
                raise HTTPException(
                    status_code=400,
                    detail="SIGNATURE_ALREADY_GIVEN: Approver has already signed this change request",
                )

            # 6. Note required for staff_l4 or rejection
            decision_upper = decision.upper().strip()
            is_l4 = approver.role == ApproverRole.STAFF_L4
            if (is_l4 or decision_upper == "REJECT") and (not note or not note.strip()):
                raise HTTPException(status_code=400, detail="NOTE_REQUIRED")

            # 7. Orange flags require staff_l4 signature
            has_orange = (
                has_orange_flags
                or bool(version.dry_run_orange_flags)
                or bool(
                    version.dry_run_report
                    and isinstance(version.dry_run_report, dict)
                    and version.dry_run_report.get("orange_flags")
                )
            )
            if has_orange and not is_l4:
                existing_sigs = self.repo.get_signatures_for_request(cr.request_id)
                has_l4_sig = any(s.role == ApproverRole.STAFF_L4.value for s in existing_sigs)
                if not has_l4_sig and len(existing_sigs) >= 1:
                    raise HTTPException(
                        status_code=403,
                        detail="STAFF_L4_SIGNATURE_REQUIRED: Versions with orange flags require at least 1 staff_l4 signature",
                    )

            # 8. Process Rejection vs Approval
            if decision_upper == "REJECT":
                self.repo.update_change_request_status(cr.request_id, WorkflowChangeRequestStatus.REJECTED)
                self.repo.update_version_status(version_id, WorkflowVersionStatus.DRAFT)

                log_activity(
                    action="workflow_rejected",
                    actor=approver_id,
                    input_data={"version_id": version_id, "note": note},
                    output_summary=f"Change request {cr.request_id} rejected by {approver_id}",
                    version_id=version_id,
                    request_id=cr.request_id,
                )

                return {
                    "version_id": version_id,
                    "status": WorkflowVersionStatus.DRAFT.value,
                    "rejected_by": approver_id,
                    "note": note,
                }

            # 9. Record valid signature
            self.repo.add_signature(
                request_id=cr.request_id,
                approver_id=approver_id,
                role=approver.role.value,
                note=note,
            )

            all_sigs = self.repo.get_signatures_for_request(cr.request_id)

            log_activity(
                action="workflow_approved",
                actor=approver_id,
                input_data={"version_id": version_id, "note": note},
                output_summary=f"Change request {cr.request_id} approved ({len(all_sigs)}/2 signatures)",
                version_id=version_id,
                request_id=cr.request_id,
            )

            return {
                "version_id": version_id,
                "status": WorkflowVersionStatus.AWAITING_SIGNATURES.value,
                "signatures_count": len(all_sigs),
                "required_signatures": 2,
                "signed_by": approver_id,
            }

    def activate_version(
        self,
        version_id: str,
        actor_id: str,
        effective_from: datetime | None = None,
        dryrun_blocking_flags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Atomically activate a workflow version.

        Guarantees:
        1. Actor is staff_l4.
        2. At least 2 distinct signatures.
        3. At least 1 staff_l4 signature.
        4. No blocking flags present.
        5. Atomic transition: previous active becomes SUPERSEDED, target becomes ACTIVE.
        6. Invalidates R2 runtime cache.
        """
        with _workflow_lock:
            # 1. Actor is staff_l4
            actor = get_approver(actor_id)
            if not actor or not can_activate_workflow(actor.role):
                raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE: Only staff_l4 can activate")

            # 2. Version exists
            version = self.repo.get_version(version_id)
            if not version:
                raise HTTPException(status_code=404, detail="WORKFLOW_VERSION_NOT_FOUND")

            # 3. Check blocking flags from server-stored dry-run record
            flags = list(version.dry_run_blocking_flags or [])
            if (
                version.dry_run_report
                and isinstance(version.dry_run_report, dict)
                and "blocking_flags" in version.dry_run_report
            ):
                flags.extend(version.dry_run_report["blocking_flags"])
            if dryrun_blocking_flags:
                flags.extend(dryrun_blocking_flags)

            found_blocking = [f for f in flags if f in BLOCKING_FLAGS]
            if found_blocking:
                log_activity(
                    action="workflow_blocking_flag",
                    actor=actor_id,
                    input_data={"version_id": version_id, "blocking_flags": found_blocking},
                    output_summary=f"Activation blocked for version {version_id} due to red flags: {', '.join(found_blocking)}",
                    version_id=version_id,
                )
                raise HTTPException(
                    status_code=422,
                    detail=f"BLOCKING_FLAGS_PRESENT: Cannot activate with red flags: {', '.join(found_blocking)}",
                )

            # 4. Check version state
            if version.status != WorkflowVersionStatus.AWAITING_SIGNATURES:
                raise HTTPException(
                    status_code=409,
                    detail=f"INVALID_STATE: Cannot activate version in status {version.status}",
                )

            # 4. Check change request & signatures
            cr = self.repo.get_active_change_request_by_version(version_id)
            if not cr:
                raise HTTPException(status_code=400, detail="INSUFFICIENT_SIGNATURES: No change request found")

            signatures = self.repo.get_signatures_for_request(cr.request_id)
            approver_ids = {sig.approver_id for sig in signatures}

            if len(signatures) < 2 or len(approver_ids) < 2:
                raise HTTPException(
                    status_code=400,
                    detail=f"INSUFFICIENT_SIGNATURES: Requires 2 distinct signatures (currently {len(signatures)})",
                )

            has_l4 = any(sig.role == ApproverRole.STAFF_L4.value for sig in signatures)
            if not has_l4:
                raise HTTPException(
                    status_code=400,
                    detail="MISSING_L4_SIGNATURE: Requires at least one staff_l4 signature",
                )

            # 5. Atomic activation in repository
            activated, prev_active = self.repo.activate_version(
                version_id=version_id,
                actor_id=actor_id,
                effective_from=effective_from,
            )

            # 6. Invalidate R2 runtime cache
            invalidate_runtime_cache(activated.workflow_id)

            # 7. Audit logging
            log_activity(
                action="workflow_activated",
                actor=actor_id,
                input_data={
                    "version_id": version_id,
                    "previous_active": prev_active.version_id if prev_active else None,
                },
                output_summary=f"Workflow version {version_id} is now ACTIVE (superseded {prev_active.version_id if prev_active else 'none'})",
                version_id=version_id,
                workflow_id=activated.workflow_id,
                content_hash=activated.content_hash,
                param_version_id=activated.param_version_id,
            )

            return {
                "workflow_version_id": activated.version_id,
                "version_id": activated.version_id,
                "workflow_id": activated.workflow_id,
                "content_hash": activated.content_hash,
                "param_version_id": activated.param_version_id,
                "status": WorkflowVersionStatus.ACTIVE.value,
                "previous_active_version_id": prev_active.version_id if prev_active else None,
                "activated_at": activated.activated_at.isoformat() if activated.activated_at else None,
            }

    def rollback_version(
        self,
        version_id: str,
        actor_id: str,
        note: str,
    ) -> dict[str, Any]:
        """Break-glass rollback to a previously ACTIVE version.

        Guarantees:
        1. Actor is staff_l4 or security_officer.
        2. Note is required.
        3. Target version was previously ACTIVE (or SUPERSEDED).
        4. Faulty version becomes ARCHIVED, target becomes ACTIVE.
        5. Invalidates R2 runtime cache.
        """
        with _workflow_lock:
            # 1. Actor permission
            actor = get_approver(actor_id)
            if not actor or not can_rollback_workflow(actor.role):
                raise HTTPException(
                    status_code=403, detail="INSUFFICIENT_ROLE: Only staff_l4 or security_officer can rollback"
                )

            # 2. Note required
            if not note or not note.strip():
                raise HTTPException(status_code=400, detail="NOTE_REQUIRED: Rollback requires a reason note")

            # 3. Target version exists
            target = self.repo.get_version(version_id)
            if not target:
                raise HTTPException(status_code=404, detail="WORKFLOW_VERSION_NOT_FOUND")

            # 4. Target was previously active
            if target.status not in (WorkflowVersionStatus.SUPERSEDED, WorkflowVersionStatus.ACTIVE):
                raise HTTPException(
                    status_code=422,
                    detail=f"TARGET_VERSION_NEVER_ACTIVE: Cannot rollback to version with status {target.status}",
                )

            # 5. Perform atomic rollback
            reactivated, archived = self.repo.rollback_version(
                target_version_id=version_id,
                actor_id=actor_id,
                reason=note,
            )

            # 6. Invalidate R2 runtime cache
            invalidate_runtime_cache(reactivated.workflow_id)

            # 7. Audit log
            log_activity(
                action="workflow_rollback",
                actor=actor_id,
                input_data={"target_version_id": version_id, "reason": note},
                output_summary=f"Break-glass rollback to version {version_id} (archived {archived.version_id if archived else 'none'})",
                version_id=version_id,
                workflow_id=reactivated.workflow_id,
                content_hash=reactivated.content_hash,
                param_version_id=reactivated.param_version_id,
            )

            return {
                "rolled_back_to_version_id": reactivated.version_id,
                "workflow_version_id": reactivated.version_id,
                "content_hash": reactivated.content_hash,
                "param_version_id": reactivated.param_version_id,
                "status": WorkflowVersionStatus.ACTIVE.value,
                "archived_faulty_version_id": archived.version_id if archived else None,
                "executed_by": actor_id,
                "activated_at": reactivated.activated_at.isoformat() if reactivated.activated_at else None,
            }


workflow_approval_service = WorkflowApprovalService()

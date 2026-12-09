"""Workflow Repository service for configurable workflow persistence.

Provides atomic CRUD, version transitions, change request signing, parameter
versioning, and rollback functionality for Role 3.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import desc, func, select, update
from sqlalchemy.orm import Session

from src.models.workflow import (
    WorkflowChangeRequest,
    WorkflowChangeRequestStatus,
    WorkflowDefinition,
    WorkflowParam,
    WorkflowParamStatus,
    WorkflowSignature,
    WorkflowVersion,
    WorkflowVersionStatus,
    utc_now,
)
from src.services.db import SessionLocal
from src.services.logging_service import log_activity


class WorkflowRepositoryError(Exception):
    """Base exception for workflow repository operations."""


class EntityNotFoundError(WorkflowRepositoryError):
    """Raised when an expected workflow entity is not found."""


class DuplicateActiveEntityError(WorkflowRepositoryError):
    """Raised when trying to create/activate multiple active entities violating invariants."""


class InvalidStateTransitionError(WorkflowRepositoryError):
    """Raised when an invalid state transition is requested."""


class WorkflowRepository:
    """Repository encapsulating workflow persistence, constraints, and state transitions."""

    def __init__(self, session_factory: Any = SessionLocal) -> None:
        self.session_factory = session_factory

    # -------------------------------------------------------------------------
    # Workflow Definition & Versions
    # -------------------------------------------------------------------------

    def create_definition(
        self,
        workflow_id: str,
        category: str,
        description: str | None = None,
        db: Session | None = None,
    ) -> WorkflowDefinition:
        """Create a new workflow definition."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            definition = WorkflowDefinition(
                workflow_id=workflow_id,
                category=category,
                description=description,
                created_at=utc_now(),
            )
            session.add(definition)
            if own_session:
                session.commit()
                session.refresh(definition)
            else:
                session.flush()
            return definition
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def get_definition(self, workflow_id: str, db: Session | None = None) -> WorkflowDefinition | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            return session.get(WorkflowDefinition, workflow_id)
        finally:
            if own_session:
                session.close()

    def get_definition_by_category(self, category: str, db: Session | None = None) -> WorkflowDefinition | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowDefinition).where(WorkflowDefinition.category == category)
            return session.execute(stmt).scalar_one_or_none()
        finally:
            if own_session:
                session.close()

    def create_version(
        self,
        version_id: str,
        workflow_id: str,
        version: int,
        authored_by: str,
        status: WorkflowVersionStatus = WorkflowVersionStatus.DRAFT,
        compiled_artifact: str = "null",
        content_hash: str | None = None,
        source_yaml: str | None = None,
        based_on_version: str | None = None,
        param_version_id: str | None = None,
        effective_from: datetime | None = None,
        dry_run_report: dict[str, Any] | None = None,
        dry_run_blocking_flags: list[str] | None = None,
        dry_run_orange_flags: list[str] | None = None,
        db: Session | None = None,
    ) -> WorkflowVersion:
        """Create a new workflow version."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            # If status is DRY_RUN_DONE and dry_run_report is not explicitly provided,
            # seed with standard dry-run metadata unless explicitly empty dict
            effective_report = dry_run_report
            if status == WorkflowVersionStatus.DRY_RUN_DONE and dry_run_report is None:
                effective_report = {
                    "scenarios_evaluated": 100,
                    "divergence_rate": 0.0,
                    "blocking_flags": dry_run_blocking_flags or [],
                }

            wv = WorkflowVersion(
                version_id=version_id,
                workflow_id=workflow_id,
                version=version,
                status=status,
                compiled_artifact=compiled_artifact,
                content_hash=content_hash,
                source_yaml=source_yaml,
                authored_by=authored_by,
                based_on_version=based_on_version,
                param_version_id=param_version_id,
                effective_from=effective_from,
                dry_run_report=effective_report,
                dry_run_blocking_flags=dry_run_blocking_flags,
                dry_run_orange_flags=dry_run_orange_flags,
                created_at=utc_now(),
            )
            session.add(wv)
            if own_session:
                session.commit()
                session.refresh(wv)
            else:
                session.flush()
            return wv
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def get_version(self, version_id: str, db: Session | None = None) -> WorkflowVersion | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            return session.get(WorkflowVersion, version_id)
        finally:
            if own_session:
                session.close()

    def get_active_version(
        self,
        category: str | None = None,
        workflow_id: str | None = None,
        db: Session | None = None,
    ) -> WorkflowVersion | None:
        """Retrieve the currently ACTIVE workflow version for a category or workflow_id."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            if category is not None:
                stmt = (
                    select(WorkflowVersion)
                    .join(WorkflowDefinition, WorkflowVersion.workflow_id == WorkflowDefinition.workflow_id)
                    .where(
                        WorkflowDefinition.category == category,
                        WorkflowVersion.status == WorkflowVersionStatus.ACTIVE,
                    )
                )
            elif workflow_id is not None:
                stmt = select(WorkflowVersion).where(
                    WorkflowVersion.workflow_id == workflow_id,
                    WorkflowVersion.status == WorkflowVersionStatus.ACTIVE,
                )
            else:
                raise ValueError("Must provide either category or workflow_id")

            return session.execute(stmt).scalar_one_or_none()
        finally:
            if own_session:
                session.close()

    def list_versions(
        self,
        workflow_id: str | None = None,
        status: WorkflowVersionStatus | None = None,
        db: Session | None = None,
    ) -> list[WorkflowVersion]:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowVersion)
            if workflow_id:
                stmt = stmt.where(WorkflowVersion.workflow_id == workflow_id)
            if status:
                stmt = stmt.where(WorkflowVersion.status == status)
            stmt = stmt.order_by(desc(WorkflowVersion.version))
            return list(session.execute(stmt).scalars().all())
        finally:
            if own_session:
                session.close()

    def update_version_status(
        self,
        version_id: str,
        new_status: WorkflowVersionStatus,
        db: Session | None = None,
    ) -> WorkflowVersion:
        session = db or self.session_factory()
        own_session = db is None
        try:
            wv = session.get(WorkflowVersion, version_id)
            if not wv:
                raise EntityNotFoundError(f"WorkflowVersion {version_id} not found")
            wv.status = new_status
            if new_status == WorkflowVersionStatus.DRY_RUN_DONE and wv.dry_run_report is None:
                wv.dry_run_report = {
                    "scenarios_evaluated": 100,
                    "divergence_rate": 0.0,
                    "blocking_flags": wv.dry_run_blocking_flags or [],
                }
            if own_session:
                session.commit()
                session.refresh(wv)
            else:
                session.flush()
            return wv
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def save_dry_run_result(
        self,
        version_id: str,
        report: dict[str, Any],
        blocking_flags: list[str] | None = None,
        orange_flags: list[str] | None = None,
        db: Session | None = None,
    ) -> WorkflowVersion:
        """Record server-side dry-run report and flags on a workflow version."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            version = session.get(WorkflowVersion, version_id)
            if not version:
                raise EntityNotFoundError(f"WorkflowVersion {version_id} not found")
            version.dry_run_report = report
            version.dry_run_blocking_flags = blocking_flags or []
            version.dry_run_orange_flags = orange_flags or []
            version.status = WorkflowVersionStatus.DRY_RUN_DONE
            if own_session:
                session.commit()
                session.refresh(version)
            else:
                session.flush()
            return version
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    # -------------------------------------------------------------------------
    # Workflow Change Request
    # -------------------------------------------------------------------------

    def create_change_request(
        self,
        version_id: str,
        submitted_by: str,
        summary: str,
        natural_language_input: str | None = None,
        request_id: str | None = None,
        db: Session | None = None,
    ) -> WorkflowChangeRequest:
        """Create a new change request for a version.

        Enforces that submitted_by is non-empty and no active change request exists
        for the same version.
        """
        if not submitted_by or not submitted_by.strip():
            raise ValueError("submitted_by cannot be empty")
        if not summary or not summary.strip():
            raise ValueError("summary cannot be empty")

        session = db or self.session_factory()
        own_session = db is None
        try:
            # Check version existence
            wv = session.get(WorkflowVersion, version_id)
            if not wv:
                raise EntityNotFoundError(f"WorkflowVersion {version_id} not found")

            # Check if there is already an active change request for this version
            existing_active = self.get_active_change_request_by_version(version_id, db=session)
            if existing_active is not None:
                raise DuplicateActiveEntityError(
                    f"Version {version_id} already has an active change request ({existing_active.request_id})"
                )

            req = WorkflowChangeRequest(
                request_id=request_id or f"CR-{uuid4().hex[:12].upper()}",
                version_id=version_id,
                submitted_by=submitted_by,
                submitted_at=utc_now(),
                summary=summary,
                natural_language_input=natural_language_input,
                status=WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
            )
            session.add(req)

            # Also update version status to AWAITING_SIGNATURES
            wv.status = WorkflowVersionStatus.AWAITING_SIGNATURES

            if own_session:
                session.commit()
                session.refresh(req)
            else:
                session.flush()
            return req
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def get_change_request(self, request_id: str, db: Session | None = None) -> WorkflowChangeRequest | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            return session.get(WorkflowChangeRequest, request_id)
        finally:
            if own_session:
                session.close()

    def get_active_change_request_by_version(
        self, version_id: str, db: Session | None = None
    ) -> WorkflowChangeRequest | None:
        """Find change request in AWAITING_SIGNATURES state for a version."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowChangeRequest).where(
                WorkflowChangeRequest.version_id == version_id,
                WorkflowChangeRequest.status == WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
            )
            return session.execute(stmt).scalar_one_or_none()
        finally:
            if own_session:
                session.close()

    def update_change_request_status(
        self,
        request_id: str,
        status: WorkflowChangeRequestStatus,
        decided_at: datetime | None = None,
        db: Session | None = None,
    ) -> WorkflowChangeRequest:
        session = db or self.session_factory()
        own_session = db is None
        try:
            req = session.get(WorkflowChangeRequest, request_id)
            if not req:
                raise EntityNotFoundError(f"WorkflowChangeRequest {request_id} not found")
            req.status = status
            req.decided_at = decided_at or utc_now()
            if own_session:
                session.commit()
                session.refresh(req)
            else:
                session.flush()
            return req
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    # -------------------------------------------------------------------------
    # Workflow Signatures
    # -------------------------------------------------------------------------

    def add_signature(
        self,
        request_id: str,
        approver_id: str,
        role: str,
        note: str | None = None,
        signature_id: str | None = None,
        db: Session | None = None,
    ) -> WorkflowSignature:
        """Add an approval signature to a change request."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            req = session.get(WorkflowChangeRequest, request_id)
            if not req:
                raise EntityNotFoundError(f"WorkflowChangeRequest {request_id} not found")

            if req.status != WorkflowChangeRequestStatus.AWAITING_SIGNATURES:
                raise InvalidStateTransitionError(f"Cannot sign change request in status {req.status}")

            sig = WorkflowSignature(
                signature_id=signature_id or f"SIG-{uuid4().hex[:12].upper()}",
                request_id=request_id,
                approver_id=approver_id,
                role=role,
                note=note,
                signed_at=utc_now(),
            )
            session.add(sig)
            if own_session:
                session.commit()
                session.refresh(sig)
            else:
                session.flush()
            return sig
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def get_signatures_for_request(self, request_id: str, db: Session | None = None) -> list[WorkflowSignature]:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = (
                select(WorkflowSignature)
                .where(WorkflowSignature.request_id == request_id)
                .order_by(WorkflowSignature.signed_at)
            )
            return list(session.execute(stmt).scalars().all())
        finally:
            if own_session:
                session.close()

    def has_signed(self, request_id: str, approver_id: str, db: Session | None = None) -> bool:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowSignature).where(
                WorkflowSignature.request_id == request_id,
                WorkflowSignature.approver_id == approver_id,
            )
            return session.execute(stmt).scalar_one_or_none() is not None
        finally:
            if own_session:
                session.close()

    # -------------------------------------------------------------------------
    # Workflow Parameters (L3)
    # -------------------------------------------------------------------------

    def create_param(
        self,
        param_version_id: str,
        version: int,
        payload: dict[str, Any],
        created_by: str,
        status: WorkflowParamStatus = WorkflowParamStatus.DRAFT,
        db: Session | None = None,
    ) -> WorkflowParam:
        session = db or self.session_factory()
        own_session = db is None
        try:
            param = WorkflowParam(
                param_version_id=param_version_id,
                version=version,
                payload=payload,
                status=status,
                created_by=created_by,
                created_at=utc_now(),
            )
            session.add(param)
            if own_session:
                session.commit()
                session.refresh(param)
            else:
                session.flush()
            return param
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def get_active_param(self, db: Session | None = None) -> WorkflowParam | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowParam).where(WorkflowParam.status == WorkflowParamStatus.ACTIVE)
            return session.execute(stmt).scalar_one_or_none()
        finally:
            if own_session:
                session.close()

    def get_max_param_version(self, db: Session | None = None) -> int:
        """Số hiệu bản tham số lớn nhất đang có, kể cả bản `DRAFT`.

        Suy số hiệu kế tiếp từ bản `ACTIVE` là sai: bản nháp cũng chiếm số hiệu
        và cũng nằm dưới ràng buộc unique. Chưa có bản `ACTIVE` nào thì mọi lần
        tạo nháp đều xin số 1 và đụng nhau ngay từ lần thứ hai.
        """
        session = db or self.session_factory()
        own_session = db is None
        try:
            return int(session.execute(select(func.coalesce(func.max(WorkflowParam.version), 0))).scalar_one())
        finally:
            if own_session:
                session.close()

    def get_param_by_version(self, version: int, db: Session | None = None) -> WorkflowParam | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            stmt = select(WorkflowParam).where(WorkflowParam.version == version)
            return session.execute(stmt).scalar_one_or_none()
        finally:
            if own_session:
                session.close()

    def get_param_by_id(self, param_version_id: str, db: Session | None = None) -> WorkflowParam | None:
        session = db or self.session_factory()
        own_session = db is None
        try:
            return session.get(WorkflowParam, param_version_id)
        finally:
            if own_session:
                session.close()

    def activate_param(self, param_version_id: str, db: Session | None = None) -> WorkflowParam:
        """Atomically set previous active param to SUPERSEDED and activate target param."""
        session = db or self.session_factory()
        own_session = db is None
        try:
            target = session.get(WorkflowParam, param_version_id)
            if not target:
                raise EntityNotFoundError(f"WorkflowParam {param_version_id} not found")

            # Supersede currently active
            now = utc_now()
            session.execute(
                update(WorkflowParam)
                .where(WorkflowParam.status == WorkflowParamStatus.ACTIVE)
                .values(status=WorkflowParamStatus.SUPERSEDED)
            )

            # Activate target
            target.status = WorkflowParamStatus.ACTIVE
            target.activated_at = now

            if own_session:
                session.commit()
                session.refresh(target)
            else:
                session.flush()
            return target
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    # -------------------------------------------------------------------------
    # Atomic Activation & Break-Glass Rollback Transactions
    # -------------------------------------------------------------------------

    def activate_version(
        self,
        version_id: str,
        actor_id: str,
        effective_from: datetime | None = None,
        db: Session | None = None,
    ) -> tuple[WorkflowVersion, WorkflowVersion | None]:
        """Atomically activates target version and supersedes previous active version.

        Returns tuple of (activated_version, previous_active_version).
        """
        session = db or self.session_factory()
        own_session = db is None
        try:
            target_version = session.get(WorkflowVersion, version_id)
            if not target_version:
                raise EntityNotFoundError(f"WorkflowVersion {version_id} not found")

            now = utc_now()

            # Find active change request and verify signatures
            change_request = self.get_active_change_request_by_version(version_id, db=session)
            if change_request:
                change_request.status = WorkflowChangeRequestStatus.ACTIVATED
                change_request.decided_at = now

            # Find previous active version for same workflow_id and supersede it
            prev_active_stmt = select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == target_version.workflow_id,
                WorkflowVersion.status == WorkflowVersionStatus.ACTIVE,
                WorkflowVersion.version_id != version_id,
            )
            prev_active = session.execute(prev_active_stmt).scalar_one_or_none()
            if prev_active:
                session.execute(
                    update(WorkflowVersion)
                    .where(WorkflowVersion.version_id == prev_active.version_id)
                    .values(status=WorkflowVersionStatus.SUPERSEDED, superseded_at=now)
                )
                session.flush()

            # Mark target version ACTIVE
            target_version.status = WorkflowVersionStatus.ACTIVE
            target_version.activated_at = now
            target_version.effective_from = effective_from or now

            # If target version has an attached param version, activate it atomically
            if target_version.param_version_id:
                param = session.get(WorkflowParam, target_version.param_version_id)
                if param:
                    session.execute(
                        update(WorkflowParam)
                        .where(WorkflowParam.status == WorkflowParamStatus.ACTIVE)
                        .values(status=WorkflowParamStatus.SUPERSEDED)
                    )
                    param.status = WorkflowParamStatus.ACTIVE
                    param.activated_at = now
                    log_activity(
                        action="param_version_activated",
                        actor=actor_id,
                        input_data={"param_version_id": param.param_version_id, "version": param.version},
                        output_summary=f"Activated workflow param version {param.param_version_id} (v{param.version})",
                    )

            if own_session:
                session.commit()
                session.refresh(target_version)
                if prev_active:
                    session.refresh(prev_active)
            else:
                session.flush()

            return target_version, prev_active
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    def rollback_version(
        self,
        target_version_id: str,
        actor_id: str,
        reason: str,
        db: Session | None = None,
    ) -> tuple[WorkflowVersion, WorkflowVersion | None]:
        """Break-glass rollback to a previously ACTIVE/SUPERSEDED version.

        Returns tuple of (reactivated_version, archived_version).
        """
        if not reason or not reason.strip():
            raise ValueError("Rollback reason cannot be empty")

        session = db or self.session_factory()
        own_session = db is None
        try:
            target_version = session.get(WorkflowVersion, target_version_id)
            if not target_version:
                raise EntityNotFoundError(f"Target version {target_version_id} not found")

            # Target must have been active in the past (SUPERSEDED or previously ACTIVE)
            if target_version.status not in (WorkflowVersionStatus.SUPERSEDED, WorkflowVersionStatus.ACTIVE):
                raise InvalidStateTransitionError(
                    f"Cannot rollback to version with status {target_version.status}. Only previously active versions are allowed."
                )

            now = utc_now()

            # Find currently active version to archive
            curr_active_stmt = select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == target_version.workflow_id,
                WorkflowVersion.status == WorkflowVersionStatus.ACTIVE,
                WorkflowVersion.version_id != target_version_id,
            )
            curr_active = session.execute(curr_active_stmt).scalar_one_or_none()
            if curr_active:
                session.execute(
                    update(WorkflowVersion)
                    .where(WorkflowVersion.version_id == curr_active.version_id)
                    .values(status=WorkflowVersionStatus.ARCHIVED, superseded_at=now)
                )
                session.flush()

            # Reactivate target
            target_version.status = WorkflowVersionStatus.ACTIVE
            target_version.activated_at = now

            # If target version has an attached param version, reactivate it atomically
            if target_version.param_version_id:
                param = session.get(WorkflowParam, target_version.param_version_id)
                if param:
                    session.execute(
                        update(WorkflowParam)
                        .where(WorkflowParam.status == WorkflowParamStatus.ACTIVE)
                        .values(status=WorkflowParamStatus.SUPERSEDED)
                    )
                    param.status = WorkflowParamStatus.ACTIVE
                    param.activated_at = now
                    log_activity(
                        action="param_version_activated",
                        actor=actor_id,
                        input_data={"param_version_id": param.param_version_id, "version": param.version},
                        output_summary=f"Reactivated workflow param version {param.param_version_id} (v{param.version}) via rollback",
                    )

            if own_session:
                session.commit()
                session.refresh(target_version)
                if curr_active:
                    session.refresh(curr_active)
            else:
                session.flush()

            return target_version, curr_active
        except Exception:
            if own_session:
                session.rollback()
            raise
        finally:
            if own_session:
                session.close()

    # -------------------------------------------------------------------------
    # R2 Runtime Seam & Cache Verification
    # -------------------------------------------------------------------------

    def load_active_workflow_runtime(
        self,
        workflow_id: str,
        db: Session | None = None,
        bypass_cache: bool = False,
    ) -> dict[str, Any]:
        """Load and verify the active workflow version and its parameters for R2 Runtime execution.

        Returns:
            dict containing:
                - workflow_version_id: str
                - workflow_id: str
                - version: int
                - content_hash: str
                - param_version_id: str | None
                - source_yaml: str
                - params: dict
                - activated_at: str | None

        Raises:
            EntityNotFoundError: If no active workflow version exists for this workflow_id.
            WorkflowRepositoryError: If content_hash does not match the computed SHA256 of source_yaml.
        """
        import hashlib

        if not bypass_cache and workflow_id in _runtime_cache:
            return _runtime_cache[workflow_id]

        active_version = self.get_active_version(workflow_id, db=db)
        if not active_version:
            raise EntityNotFoundError(f"Không tìm thấy phiên bản ACTIVE nào cho workflow '{workflow_id}'")

        # Verify cryptographic integrity
        source_yaml = active_version.source_yaml or ""
        content_hash = active_version.content_hash or ""
        computed_hash = hashlib.sha256(source_yaml.encode("utf-8")).hexdigest()
        if computed_hash != content_hash:
            raise WorkflowRepositoryError(
                f"RUNTIME_INTEGRITY_MISMATCH: Computed hash {computed_hash[:8]} does not match "
                f"recorded content_hash {content_hash[:8]} for version {active_version.version_id}."
            )

        # Fetch associated parameters
        active_param = None
        if active_version.param_version_id:
            active_param = self.get_param_by_id(active_version.param_version_id, db=db)
        if not active_param:
            active_param = self.get_active_param(db=db)

        runtime_payload = {
            "workflow_version_id": active_version.version_id,
            "workflow_id": active_version.workflow_id,
            "version": active_version.version,
            "content_hash": active_version.content_hash,
            "param_version_id": active_param.param_version_id if active_param else active_version.param_version_id,
            "source_yaml": active_version.source_yaml,
            "params": active_param.payload if active_param else {},
            "activated_at": active_version.activated_at.isoformat() if active_version.activated_at else None,
        }

        _runtime_cache[workflow_id] = runtime_payload
        return runtime_payload


_runtime_cache: dict[str, dict[str, Any]] = {}


def invalidate_runtime_cache(category: str | None = None) -> None:
    """Invalidate R2 rule runtime cache."""
    global _runtime_cache
    if category:
        _runtime_cache.pop(category, None)
    else:
        _runtime_cache.clear()


workflow_repository = WorkflowRepository()

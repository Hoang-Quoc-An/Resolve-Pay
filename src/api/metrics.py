"""Approval measurement endpoint for the M1 staff dashboard."""

from fastapi import APIRouter

from src.services.approval_service import get_approval_metrics

router = APIRouter(prefix="/metrics", tags=["Approval Metrics"])


@router.get("/approvals")
async def get_approval_metrics_endpoint() -> dict:
    """Aggregate non-simulated approval outcomes for staff and workflow review."""
    return get_approval_metrics()

from src.agents.state import ProposalStatus, RiskScore
from src.models.schemas import RefundProposal
from src.services.approval_service import clear_approval_store, get_approval_metrics, register_proposal


def test_metrics_groups_real_proposals_and_excludes_simulations():
    clear_approval_store()
    real_proposal = RefundProposal(
        proposal_id="RP-METRIC-REAL",
        ticket_id="TCK-METRIC-REAL",
        amount=250_000,
        option="rollback_ky_thuat",
        risk_score=RiskScore.LOW,
        status=ProposalStatus.EXECUTED,
        recommended_tier="L1",
        txn_snapshot={"is_simulated": False},
    )
    real_proposal.param_version_id = "wp-2"
    register_proposal(real_proposal)
    register_proposal(
        RefundProposal(
            proposal_id="RP-METRIC-SIM",
            ticket_id="TCK-METRIC-SIM",
            amount=999_999,
            option="rollback_ky_thuat",
            risk_score=RiskScore.LOW,
            status=ProposalStatus.EXECUTED,
            recommended_tier="L1",
            param_version_id="wp-2",
            txn_snapshot={"is_simulated": True},
        )
    )

    metrics = get_approval_metrics()

    assert metrics["by_workflow_version"]["wp-2"] == {
        "proposals_created": 1,
        "executed_refund_total": 250_000,
        "rejection_rate": 0,
        "reappeal_rate": 0,
    }

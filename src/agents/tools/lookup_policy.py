"""LangChain tool for resolving policy citations at transaction time."""

from langchain_core.tools import tool

from src.models.policy import PolicyNotEffectiveError, PolicyOverlapError
from src.services.logging_service import log_activity
from src.services.policy_service import resolve_policy


@tool
def lookup_policy(
    clause_code: str,
    transaction_created_at: str,
    ticket_id: str | None = None,
) -> dict:
    """Return the policy effective when the transaction occurred."""
    try:
        policy = resolve_policy(
            clause_code=clause_code,
            transaction_created_at=transaction_created_at,
        )
        if ticket_id:
            log_activity(
                ticket_id=ticket_id,
                actor="AI_AGENT",
                action="LOOKUP_POLICY",
                input_data={
                    "clause_code": clause_code,
                    "transaction_created_at": transaction_created_at,
                },
                output_summary=(f"Tra cứu chính sách {clause_code} thành công: outcome={policy.outcome.value}"),
            )

        return {
            "policy_id": policy.policy_id,
            "clause_code": policy.clause_code,
            "source_type": policy.source_type.value,
            "source_ref": policy.source_ref,
            "outcome": policy.outcome.value,
            "citation_customer": policy.citation_customer,
            "citation_internal": policy.citation_internal,
        }
    except PolicyNotEffectiveError as exc:
        return {
            "error_code": "POLICY_NOT_EFFECTIVE",
            "message": str(exc),
        }
    except PolicyOverlapError as exc:
        return {
            "error_code": "POLICY_OVERLAP",
            "message": str(exc),
        }

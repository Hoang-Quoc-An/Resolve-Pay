from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.agents.nodes.decision_nodes import (
    guardrail_and_hitl_node,
    investigate_and_classify_node,
    verify_identity_node,
)
from src.agents.nodes.response_node import generate_cskh_response_node
from src.agents.state import AgentState, TicketState


def route_after_identity(state: AgentState) -> str:
    """Định tuyến sau khi xác thực danh tính."""
    terminal_identity_states = {
        TicketState.CLOSED.value,
        TicketState.PENDING_HUMAN_REVIEW.value,
    }
    if state.get("error") or state.get("state") in terminal_identity_states:
        return "generate_cskh_response"
    return "investigate_and_classify"


def build_graph() -> CompiledStateGraph:
    """Xây dựng LangGraph StateGraph điều phối vòng đời khiếu nại (Engine NV3)."""
    graph = StateGraph(AgentState)

    # 1. Thêm các Nodes
    graph.add_node("verify_identity", verify_identity_node)
    graph.add_node("investigate_and_classify", investigate_and_classify_node)
    graph.add_node("guardrail_and_hitl", guardrail_and_hitl_node)
    graph.add_node("generate_cskh_response", generate_cskh_response_node)

    # 2. Thiết lập Luồng thực thi & Edges
    graph.set_entry_point("verify_identity")

    graph.add_conditional_edges(
        "verify_identity",
        route_after_identity,
        {
            "generate_cskh_response": "generate_cskh_response",
            "investigate_and_classify": "investigate_and_classify",
        },
    )

    graph.add_edge("investigate_and_classify", "guardrail_and_hitl")
    graph.add_edge("guardrail_and_hitl", "generate_cskh_response")
    graph.add_edge("generate_cskh_response", END)

    return graph.compile()


agent = build_graph()

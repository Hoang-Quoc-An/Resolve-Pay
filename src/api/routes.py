from fastapi import APIRouter, HTTPException

from src.agents.graph import agent
from src.api.approval_queue import router as approval_queue_router
from src.api.assistant import router as assistant_router
from src.api.assistant_intake import router as assistant_intake_router
from src.api.complaint_lists import router as complaint_lists_router
from src.api.conversations import router as conversations_router
from src.api.metrics import router as metrics_router
from src.api.nlu import router as nlu_router
from src.api.payments import router as payments_router
from src.api.policies import router as policies_router
from src.api.policy_conversation import router as policy_conversation_router
from src.api.proposals import router as proposals_router
from src.api.returns import router as returns_router
from src.api.tickets import router as tickets_router
from src.api.transactions import router as transactions_router
from src.api.transfers import router as transfers_router
from src.api.wallet import router as wallet_router
from src.api.workflow_params import router as workflow_params_router
from src.api.workflow_versions import router as workflow_versions_router
from src.api.workflows import router as workflows_router
from src.models.schemas import ChatRequest, ChatResponse

router = APIRouter()
router.include_router(proposals_router)
router.include_router(approval_queue_router)
router.include_router(assistant_router)
# R2 là owner tích hợp duy nhất của file này. Router mới của R2 và R4 chỉ được
# cắm vào sau khi test backend của chính router đó đã xanh.
router.include_router(assistant_intake_router)
router.include_router(policy_conversation_router)
router.include_router(metrics_router)
router.include_router(nlu_router)
router.include_router(transactions_router)
router.include_router(transfers_router)
router.include_router(payments_router)
router.include_router(wallet_router)
router.include_router(returns_router)
router.include_router(policies_router)
router.include_router(complaint_lists_router)
router.include_router(conversations_router)
router.include_router(tickets_router)
router.include_router(workflow_versions_router)
router.include_router(workflow_params_router)
router.include_router(workflows_router)


# ==========================================
# 2. LEGACY CHAT ENDPOINTS
# ==========================================


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """Chat với AI agent."""
    try:
        result = await agent.ainvoke({"query": request.message})
        return ChatResponse(
            response=result.get("response_message", result.get("response", "")),
            analysis=result.get("classification", ""),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/status", tags=["Agent Chat"])
async def agent_status():
    """Kiểm tra trạng thái agent."""
    return {"status": "ready", "agent": "LangGraph Agent v1.0 (NV3 Engine)"}

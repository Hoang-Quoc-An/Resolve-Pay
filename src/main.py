import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.auth import router as auth_router
from src.api.complaints import router as complaints_router
from src.api.policies import router as policies_router
from src.api.routes import router
from src.api.workflow_params import router as workflow_params_router
from src.api.workflow_versions import router as workflow_versions_router
from src.config import get_settings
from src.services.approval_service import scan_and_escalate_slas
from src.services.db import (
    SessionLocal,
    check_database_connection,
    engine,
    init_db,
    seed_database,
)
from src.services.ledger_service import reconcile
from src.services.return_service import scan_returns

logger = logging.getLogger(__name__)


async def sla_background_scanner(interval_seconds: int = 30) -> None:
    """Background task định kỳ quét và escalate các proposal quá hạn SLA."""
    while True:
        try:
            await asyncio.to_thread(scan_returns)
        except Exception:
            logger.exception("Lỗi quét yêu cầu hoàn trả")
        try:
            count = scan_and_escalate_slas()
            if count > 0:
                logger.info("SLA Scanner escalated %d overdue proposals", count)
        except Exception as e:
            logger.error("Error in SLA background scanner: %s", e)
        await asyncio.sleep(interval_seconds)


async def ledger_reconcile_scanner(interval_seconds: int) -> None:
    """Đối soát sổ cái định kỳ: kiểm I1 và I2, **cảnh báo chứ không tự sửa**.

    Sổ tự chữa mình là cách làm mất dấu vết của lỗi gốc — số dư trông đúng trở
    lại trong khi nguyên nhân vẫn còn đó. Lệch thì tài khoản vào danh sách chờ
    xử lý thủ công, và người mới là người quyết định sửa thế nào.
    """
    while True:
        try:
            with SessionLocal() as session:
                report = reconcile(session)
            if not report.is_clean:
                logger.error(
                    "Sổ cái lệch: %d journal không cân, %d tài khoản lệch số dư",
                    len(report.unbalanced_journals),
                    len(report.balance_discrepancies),
                )
        except Exception as exc:
            logger.error("Lỗi khi đối soát sổ cái: %s", exc)
        await asyncio.sleep(interval_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    init_db(engine)
    if settings.database_seed_on_startup:
        seed_database(engine)
    check_database_connection(engine)
    app.state.database_ready = True
    logger.info("Starting %s in %s mode; database ready", settings.app_name, settings.app_env)

    # 1. Quét SLA ngay khi khởi động
    try:
        scan_and_escalate_slas()
    except Exception as e:
        logger.error("Error scanning SLA on startup: %s", e)

    # 2. Bắt đầu background SLA scanner task (chỉ chạy ngoài môi trường test)
    background_tasks = []
    if os.getenv("TESTING") != "true":
        background_tasks.append(asyncio.create_task(sla_background_scanner(interval_seconds=30)))
        background_tasks.append(
            asyncio.create_task(ledger_reconcile_scanner(interval_seconds=settings.ledger_reconcile_interval))
        )

    yield

    for task in background_tasks:
        task.cancel()
    app.state.database_ready = False
    engine.dispose()
    logger.info("Shutting down")


app = FastAPI(
    title="AI20K Agent",
    description="AI Agent built with LangGraph",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Trả lỗi 500 dạng JSON thay vì để Starlette trả text trần.

    Lỗi trần đi vòng ngoài CORSMiddleware nên **không có header CORS**, và
    trình duyệt báo thành "không kết nối được tới máy chủ". Người dùng đi tìm
    mạng và cổng, trong khi nguyên nhân thật nằm ở một exception phía server.
    """
    logger.exception("Lỗi không bắt được ở %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error_code": "INTERNAL_ERROR", "message": "Lỗi phía máy chủ. Xem log để biết chi tiết."}},
    )


app.include_router(router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(complaints_router, prefix="/api/v1")
app.include_router(policies_router, prefix="/api/v1")
app.include_router(policies_router)
app.include_router(workflow_versions_router)
app.include_router(workflow_params_router)


@app.get("/health")
async def health():
    try:
        check_database_connection(engine)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "unavailable", "database": "unavailable"},
        ) from exc
    return {"status": "ok", "env": settings.app_env, "database": "ready"}

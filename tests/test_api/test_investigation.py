"""Step 5 API coverage for ticket dispatch and the feature-gated S10 demo."""

from types import SimpleNamespace

import pytest
from sqlalchemy.orm import sessionmaker

from src.api import tickets as tickets_api
from src.main import app
from src.services.db import get_db
from src.services.state_machine import ticket_repo


@pytest.fixture(autouse=True)
def reset_ticket_store():
    ticket_repo.clear()
    yield
    ticket_repo.clear()
    app.dependency_overrides.pop(get_db, None)


def _enable_debug(monkeypatch, enabled: bool) -> None:
    monkeypatch.setattr(
        tickets_api,
        "get_settings",
        lambda: SimpleNamespace(enable_debug_investigate=enabled),
    )


@pytest.mark.asyncio
async def test_debug_investigate_is_hidden_when_flag_is_off(client, monkeypatch):
    _enable_debug(monkeypatch, False)
    response = await client.post(
        "/api/v1/internal/debug/investigate",
        json={
            "tx_id": "GD-3003",
            "category": "tru_tien_hai_lan",
            "authenticated_user_id": "cus_882",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "NOT_FOUND"


@pytest.mark.usefixtures("engine_database")
@pytest.mark.asyncio
async def test_debug_duplicate_returns_four_tool_timeline_and_details(
    client,
    monkeypatch,
    engine_database,
):
    _enable_debug(monkeypatch, True)
    session_factory = sessionmaker(bind=engine_database)

    def override_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    response = await client.post(
        "/api/v1/internal/debug/investigate",
        json={
            "tx_id": "GD-3003",
            "category": "tru_tien_hai_lan",
            "authenticated_user_id": "cus_882",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["classification"] == "trung_lap_ky_thuat"
    assert payload["clause_code"] == "SOP-DUP-INTERNAL"
    assert [call["tool_name"] for call in payload["tool_calls"]] == [
        "get_transaction_status",
        "get_transaction_history",
        "check_duplicate_transaction",
        "check_fraud_signal",
    ]
    assert payload["details"] == {
        "matched_tx_id": "GD-3004",
        "duplicate_amount": 3200000,
        "time_gap_seconds": 8,
        "source": "internal",
    }


@pytest.mark.usefixtures("engine_database")
@pytest.mark.asyncio
async def test_debug_other_owner_returns_403_without_transaction_fields(
    client,
    monkeypatch,
    engine_database,
):
    _enable_debug(monkeypatch, True)
    session_factory = sessionmaker(bind=engine_database)

    def override_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    response = await client.post(
        "/api/v1/internal/debug/investigate",
        json={
            "tx_id": "GD-9999",
            "category": "tru_tien_hai_lan",
            "authenticated_user_id": "cus_882",
        },
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": {
            "error_code": "NOT_OWNER",
            "message": "Bạn không có quyền truy cập giao dịch này",
        }
    }


@pytest.mark.asyncio
async def test_other_reason_bypasses_matrix_and_returns_human_review(client):
    response = await client.post(
        "/api/v1/tickets",
        json={"ticket_id": "TCK-DEMO-R2-OTHER"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "ticket_id": "TCK-DEMO-R2-OTHER",
        "state": "PENDING_HUMAN_REVIEW",
    }
    stored = ticket_repo.get_ticket("TCK-DEMO-R2-OTHER")
    assert stored is not None
    assert not any(event.get("action") == "tool_call" for event in stored["activity_logs"])


@pytest.mark.asyncio
async def test_dispatch_requires_an_existing_ticket(client):
    response = await client.post(
        "/api/v1/tickets",
        json={"ticket_id": "TCK-DOES-NOT-EXIST"},
    )

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "TICKET_NOT_FOUND"

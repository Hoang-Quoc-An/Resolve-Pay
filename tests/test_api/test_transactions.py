"""Integration tests for the recent-transactions customer API."""

import importlib

import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.services.db import init_db, seed_database

transactions_module = importlib.import_module("src.api.transactions")


@pytest.fixture
def api_context(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'transactions-api-test.db'}")
    init_db(engine)
    seed_database(engine)
    test_session_factory = sessionmaker(bind=engine)

    def override_get_db():
        with test_session_factory() as session:
            yield session

    def decode_test_session(token: str) -> dict[str, str]:
        sessions = {
            "valid-cus-882": {"authenticated_user_id": "cus_882"},
            "valid-cus-777": {"authenticated_user_id": "cus_777"},
        }
        if token == "expired":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error_code": "SESSION_EXPIRED"},
            )
        if token not in sessions:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error_code": "SESSION_EXPIRED"},
            )
        return sessions[token]

    monkeypatch.setattr(
        transactions_module,
        "_decode_role1_session",
        decode_test_session,
    )
    app.dependency_overrides[transactions_module.get_db] = override_get_db

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.pop(transactions_module.get_db, None)


def _authorization(token: str = "valid-cus-882") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_recent_transactions_returns_only_contract_fields_for_owner(api_context):
    response = api_context.get(
        "/api/v1/accounts/acc_882/recent-transactions",
        headers=_authorization(),
    )

    assert response.status_code == 200
    transactions = response.json()["transactions"]
    assert transactions[:4] == [
        {
            "tx_id": "GD-2002",
            "amount": 750000,
            "created_at": "2026-12-05T10:30:00Z",
            "status": "PROCESSING",
        },
        {
            "tx_id": "GD-1001",
            "amount": 500000,
            "created_at": "2026-12-05T10:12:00Z",
            "status": "SUCCESS",
        },
        {
            "tx_id": "GD-3004",
            "amount": 3200000,
            "created_at": "2026-12-05T09:00:08Z",
            "status": "SUCCESS",
        },
        {
            "tx_id": "GD-3003",
            "amount": 3200000,
            "created_at": "2026-12-05T09:00:00Z",
            "status": "SUCCESS",
        },
    ]
    assert all(set(transaction) == {"tx_id", "amount", "created_at", "status"} for transaction in transactions)


@pytest.mark.parametrize("headers", [{}, _authorization("expired")])
def test_recent_transactions_rejects_missing_or_expired_session(api_context, headers):
    response = api_context.get(
        "/api/v1/accounts/acc_882/recent-transactions",
        headers=headers,
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": {
            "error_code": "SESSION_EXPIRED",
            "message": "Phiên xác thực không hợp lệ hoặc đã hết hạn.",
        }
    }


def test_recent_transactions_rejects_cross_owner(api_context):
    response = api_context.get(
        "/api/v1/accounts/acc_777/recent-transactions",
        headers=_authorization(),
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": {
            "error_code": "NOT_OWNER",
            "message": "Bạn không có quyền truy cập dữ liệu này.",
        }
    }


def test_recent_transactions_honors_limit(api_context):
    response = api_context.get(
        "/api/v1/accounts/acc_882/recent-transactions?limit=2",
        headers=_authorization(),
    )

    assert response.status_code == 200
    assert [transaction["tx_id"] for transaction in response.json()["transactions"]] == [
        "GD-2002",
        "GD-1001",
    ]


@pytest.mark.parametrize("limit", [0, 101])
def test_recent_transactions_validates_limit(api_context, limit):
    response = api_context.get(
        f"/api/v1/accounts/acc_882/recent-transactions?limit={limit}",
        headers=_authorization(),
    )

    assert response.status_code == 422


def test_agent_tools_are_not_exposed_as_public_rest_routes():
    public_paths = {route.path for route in app.routes if isinstance(getattr(route, "path", None), str)}
    tool_names = {
        "get_transaction_status",
        "get_transaction_history",
        "check_duplicate_transaction",
        "check_partner_bank_status",
        "check_fraud_signal",
    }

    assert not any(tool_name in path for path in public_paths for tool_name in tool_names)

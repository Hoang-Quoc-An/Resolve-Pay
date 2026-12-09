"""Mock Tool Stubs cho TV3 sử dụng để chạy thử nghiệm độc lập trong lúc chờ TV2 hoàn thiện bộ Tool thật."""

from typing import Any


def mock_get_transaction_status(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """1. get_transaction_status (Tool Schema 12)."""
    # Mẫu dữ liệu giả lập theo 4 category
    mock_db = {
        "GD-1001": {
            "tx_id": "GD-1001",
            "status": "SUCCESS",
            "amount": 500000,
            "currency": "VND",
            "owner_id": "cus_882",
            "counterparty_id": "cus_910",
            "money_deducted": True,
            "merchant_type": None,
        },
        "GD-1001-FRAUD": {
            "tx_id": "GD-1001-FRAUD",
            "status": "SUCCESS",
            "amount": 500000,
            "currency": "VND",
            "owner_id": "cus_882",
            "counterparty_id": "cus_999",
            "money_deducted": True,
            "merchant_type": None,
        },
        "GD-2002": {
            "tx_id": "GD-2002",
            "status": "PROCESSING",
            "amount": 1000000,
            "currency": "VND",
            "owner_id": "cus_882",
            "money_deducted": True,
            "merchant_type": None,
        },
        "GD-2002-FAILED": {
            "tx_id": "GD-2002-FAILED",
            "status": "FAILED",
            "amount": 1500000,
            "currency": "VND",
            "owner_id": "cus_882",
            "money_deducted": True,
            "merchant_type": None,
        },
        "GD-3003": {
            "tx_id": "GD-3003",
            "status": "SUCCESS",
            "amount": 3200000,
            "currency": "VND",
            "owner_id": "cus_882",
            "reference_code": "DH-9981",
            "money_deducted": True,
            "merchant_type": None,
        },
        "GD-4004": {
            "tx_id": "GD-4004",
            "status": "SUCCESS",
            "amount": 5000000,
            "currency": "VND",
            "owner_id": "cus_882",
            "money_deducted": True,
            "merchant_type": "hoc_phi",
            "service_provided": False,
        },
        "GD-4005-MOBILE": {
            "tx_id": "GD-4005-MOBILE",
            "status": "SUCCESS",
            "amount": 100000,
            "currency": "VND",
            "owner_id": "cus_882",
            "money_deducted": True,
            "merchant_type": "nap_dien_thoai",
        },
    }

    tx = mock_db.get(tx_id)
    if not tx:
        return {"error_code": "404_TX_NOT_FOUND", "message": f"Không tìm thấy giao dịch {tx_id}"}
    if tx["owner_id"] != authenticated_user_id:
        return {"error_code": "403_NOT_OWNER", "message": "Giao dịch không thuộc tài khoản người dùng"}
    return tx


def mock_get_transaction_history(account_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """2. get_transaction_history (Tool Schema 12)."""
    return {
        "transactions": [
            {
                "tx_id": "GD-3003",
                "amount": 3200000,
                "merchant_id": "m_772",
                "reference_code": "DH-9981",
                "created_at": "2026-12-05T09:00:00Z",
            },
            {
                "tx_id": "GD-3004",
                "amount": 3200000,
                "merchant_id": "m_772",
                "reference_code": "DH-9981",
                "created_at": "2026-12-05T09:00:08Z",
            },
        ]
    }


def mock_check_duplicate_transaction(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """3. check_duplicate_transaction (Tool Schema 12)."""
    if tx_id == "GD-3003":
        return {
            "duplicate_confirmed": True,
            "matched_tx_id": "GD-3004",
            "duplicate_amount": 3200000,
            "source": "internal",
            "time_gap_seconds": 8,
        }
    if tx_id == "GD-3003-THIRD-PARTY":
        return {
            "duplicate_confirmed": True,
            "matched_tx_id": "GD-3005",
            "duplicate_amount": 1000000,
            "source": "merchant_third_party",
            "time_gap_seconds": 15,
        }
    return {
        "duplicate_confirmed": False,
        "matched_tx_id": None,
        "duplicate_amount": 0,
        "source": None,
    }


def mock_check_partner_bank_status(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """4. check_partner_bank_status (Tool Schema 12)."""
    if authenticated_user_id != "cus_882":
        return {"error_code": "NOT_OWNER", "message": "Bạn không có quyền truy cập dữ liệu này."}
    return {
        "partner_status": "delayed",
        "eta_hours": 6,
        "partner_reference": "BANK-REF-5521",
    }


def mock_check_fraud_signal(tx_id: str, authenticated_user_id: str) -> dict[str, Any]:
    """5. check_fraud_signal (Tool Schema 12)."""
    if "FRAUD" in tx_id.upper():
        return {
            "fraud_flag": "suspected",
            "risk_score": "high",
            "reasons": ["velocity_alert"],
        }
    return {
        "fraud_flag": "none",
        "risk_score": "low",
        "reasons": [],
    }

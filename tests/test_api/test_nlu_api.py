"""Kiểm thử API Endpoint POST /nlu/classify — Role 1 (Huy).

Đặc tả: `docs/03-ky-thuat/03-ai-rag-va-quan-sat.md` §1.1 · ADR-007.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.main import app


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def test_nlu_classify_chuyen_nham(client: TestClient):
    response = client.post(
        "/api/v1/nlu/classify",
        json={"note": "Em chuyển 500k cho bạn nhưng gõ nhầm số điện thoại người nhận rồi ạ"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category"] == "chuyen_nham"
    assert data["reason_code"] == "wrong_recipient_number"
    assert 0.0 <= data["confidence"] <= 1.0
    assert len(data["evidence_span"]) == 2
    assert "chuyển nhầm" in data["behavioral_description"] or "nhầm số" in data["behavioral_description"]


def test_nlu_classify_tien_chua_ve(client: TestClient):
    response = client.post(
        "/api/v1/nlu/classify",
        json={"note": "Tôi chuyển tiền 3 ngày rồi mà người nhận báo chưa nhận được đồng nào"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category"] == "tien_chua_ve"
    assert data["reason_code"] == "recipient_not_received"
    assert "chưa nhận được" in data["behavioral_description"]


def test_nlu_classify_tru_tien_hai_lan(client: TestClient):
    response = client.post(
        "/api/v1/nlu/classify",
        json={"note": "Thanh toán đơn hàng 1 lần mà bị trừ tiền 2 lần liên tiếp"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category"] == "tru_tien_hai_lan"
    assert data["reason_code"] == "trung_2_lan_cung_don"


def test_nlu_classify_hoan_tien(client: TestClient):
    response = client.post(
        "/api/v1/nlu/classify",
        json={"note": "Tôi đóng học phí cho con nhưng lớp học bị hủy, yêu cầu hoàn tiền"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category"] == "hoan_tien"
    assert data["reason_code"] in ["service_not_provided", "cancelled_before_service", "third_party_failure", "other"]
    assert "hoàn tiền" in data["behavioral_description"]


def test_nlu_classify_max_length_validation(client: TestClient):
    long_text = "a" * 501
    response = client.post(
        "/api/v1/nlu/classify",
        json={"note": long_text},
    )
    assert response.status_code == 422

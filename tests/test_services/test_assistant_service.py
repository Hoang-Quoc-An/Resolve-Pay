"""The LLM may classify a category, but customer wording stays deterministic."""

import pytest

from src.services import assistant_service


@pytest.mark.asyncio
async def test_llm_category_uses_standard_reason_confirmation(monkeypatch):
    monkeypatch.setattr(assistant_service, "model_available", lambda: True)
    monkeypatch.setattr(
        assistant_service,
        "_call_llm",
        lambda _note: {
            "category": "tien_chua_ve",
            # Mô phỏng output LLM không biết mã reason nội bộ.
            "reason_code": "recipient_pending",
            "confidence": 0.9,
            "evidence": "người nhận chưa nhận được",
        },
    )

    result = await assistant_service.triage_complaint(
        "Tôi chuyển tiền thành công nhưng người nhận chưa nhận được tiền."
    )

    assert result.mode == "llm"
    assert result.reason_code == "recipient_not_received"
    assert result.confirmation_message == (
        "Mình hiểu là bạn đã chuyển tiền nhưng phía người nhận báo chưa nhận được, đúng không?"
    )

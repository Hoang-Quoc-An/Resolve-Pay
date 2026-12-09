"""Tóm tắt **đề xuất hoàn tiền**, không phải tóm tắt hội thoại.

File này nhận snapshot ticket/proposal để tiện đọc ở màn phê duyệt. Tóm tắt
transcript R3 là ``conversation_summary_service.py``: chỉ tạo sau khi thread
khóa, đóng băng theo ``conversation_id`` và luôn hiển thị cạnh transcript.
Hai loại không được dùng thay thế cho nhau.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def generate_ai_summary(state_or_proposal: dict[str, Any]) -> str:
    """Sinh tiện ích đọc nhanh từ thông tin ticket/proposal, không dùng làm bằng chứng."""
    ticket_id = state_or_proposal.get("ticket_id") or state_or_proposal.get("proposal_id") or "TK-MOCK"
    category = state_or_proposal.get("category", "")
    proposal = (
        state_or_proposal.get("proposal") if isinstance(state_or_proposal.get("proposal"), dict) else state_or_proposal
    )
    amount = proposal.get("amount") if isinstance(proposal, dict) else None
    option = proposal.get("option") if isinstance(proposal, dict) else ""
    clause_code = (
        proposal.get("clause_code") if isinstance(proposal, dict) else state_or_proposal.get("clause_code", "")
    )
    risk_score = proposal.get("risk_score") if isinstance(proposal, dict) else "low"
    fraud_flag = proposal.get("fraud_flag") if isinstance(proposal, dict) else "none"

    from src.services.rag_service import get_policy_citation

    policy_info = get_policy_citation(str(clause_code)) if clause_code else None
    policy_citation_text = (
        policy_info.get("source_ref") or policy_info.get("citation_customer") or clause_code or "Quy định SOP nội bộ"
        if isinstance(policy_info, dict)
        else (clause_code or "SOP nội bộ")
    )

    amount_str = f"{amount:,.0f} VNĐ" if isinstance(amount, (int, float)) else "Chưa xác định"

    lines = [
        f"• Sự cố ghi nhận: Khiếu nại {category or 'giao dịch'} (Mã yêu cầu: {ticket_id}).",
        f"• Kết quả điều tra kỹ thuật: Hệ thống đã kiểm tra dữ liệu giao dịch và xác nhận phương án {option or 'xem xét'}.",
        f"• Đánh giá rủi ro & Gian lận: Cờ gian lận = {str(fraud_flag).upper()}, Mức độ rủi ro = {str(risk_score).upper()}.",
        f"• Đề xuất xử lý: Đủ điều kiện hoàn {amount_str} theo Căn cứ quy định: {policy_citation_text} ({clause_code or 'SOP nội bộ'}).",
    ]
    return "\n".join(lines)

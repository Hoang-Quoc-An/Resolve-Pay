"""Unit and integration tests for NLU, AI Summary, and Policy RAG services."""

import unittest

from src.services.nlu_service import classify_customer_note
from src.services.rag_service import _plain_text_response, get_policy_citation, query_policy_chat
from src.services.summary_service import generate_ai_summary


class TestAIServices(unittest.TestCase):
    def test_nlu_fallback_classification(self):
        res1 = classify_customer_note("Tôi bị trừ tiền 2 lần cho cùng 1 món hàng")
        self.assertEqual(res1.category, "tru_tien_hai_lan")
        self.assertGreater(res1.confidence, 0.5)
        self.assertTrue("2 lần" in res1.confirmation_message or "hai lần" in res1.confirmation_message)

        res2 = classify_customer_note("Lỡ tay chuyển nhầm tiền cho tài khoản khác")
        self.assertEqual(res2.category, "chuyen_nham")
        self.assertIn("chuyển nhầm", res2.confirmation_message)

    def test_ai_summary_generation_guardrail_g3(self):
        proposal_data = {
            "ticket_id": "TCK-12345",
            "category": "tru_tien_hai_lan",
            "proposal": {
                "amount": 500000,
                "option": "hoan_tien_giao_dich_trung",
                "clause_code": "SOP-DUP-INTERNAL",
                "risk_score": "low",
                "fraud_flag": "none",
            },
        }
        summary = generate_ai_summary(proposal_data)
        self.assertIn("500,000 VNĐ", summary)
        self.assertIn("SOP-DUP-INTERNAL", summary)
        self.assertIn("LOW", summary)
        self.assertIn("NONE", summary)

    def test_policy_rag_citation_and_chat(self):
        citation = get_policy_citation("SOP-DUP-INTERNAL")
        self.assertIsNotNone(citation)
        self.assertEqual(citation["clause_code"], "SOP-DUP-INTERNAL")

        chat_res = query_policy_chat(
            "Thời hạn tra soát ngân hàng là bao nhiêu ngày?",
            audience="customer",
        )
        self.assertIn("answer", chat_res)
        self.assertIn("citations", chat_res)
        self.assertGreater(len(chat_res["citations"]), 0)
        self.assertIn("30 ngày", chat_res["answer"])
        self.assertTrue(all("source_ref" not in citation for citation in chat_res["citations"]))

    def test_policy_follow_up_keeps_question_context_and_plain_text(self):
        follow_up = query_policy_chat(
            "Vậy nếu quá hạn thì sao?",
            audience="customer",
            conversation_context=["Thời hạn tra soát giao dịch là bao lâu?"],
        )
        self.assertNotIn("không thể trả lời câu hỏi hiện tại", follow_up["answer"])
        self.assertEqual(
            _plain_text_response("## Tiêu đề\n\n**Nội dung** có `mã`\n- Một ý"),
            "Tiêu đề\n\nNội dung có mã\n• Một ý",
        )


if __name__ == "__main__":
    unittest.main()

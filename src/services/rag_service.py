"""Dịch vụ RAG Tra cứu Lai (Hybrid Search: BM25 + ChromaDB Vector Search) (Doc 28 §4 & R4).

Kết hợp BM25 (Tra cứu từ khóa & mã điều khoản) + ChromaDB Vector Search (Semantic Vector Embeddings)
bằng thuật toán Weighted Fusion, hỗ trợ tài liệu Markdown & PDF có Text Layer, phục vụ hỏi đáp đa lượt.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import yaml

from src.config import get_settings

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
POLICIES_YAML_PATH = ROOT / "data" / "policies.yaml"
INDEX_CHUNKS_PATH = ROOT / "data" / "policy_index_chunks.json"


def _chroma_dir() -> Path:
    return Path(get_settings().chroma_persist_dir)


def _load_policies() -> list[dict[str, Any]]:
    if not POLICIES_YAML_PATH.exists():
        return []
    try:
        with open(POLICIES_YAML_PATH, encoding="utf-8") as f:
            return yaml.safe_load(f) or []
    except Exception:
        return []


def _load_chunks() -> list[dict[str, Any]]:
    if INDEX_CHUNKS_PATH.exists():
        try:
            with open(INDEX_CHUNKS_PATH, encoding="utf-8") as f:
                indexed_chunks = json.load(f) or []
                if indexed_chunks:
                    return indexed_chunks
        except Exception:
            logger.warning("Không đọc được policy index; dùng registry chính sách làm chỉ mục dự phòng")

    # Docker/image mới có thể chưa được build Chroma/index. Không trả lời trống
    # trong trường hợp đó: registry YAML vẫn là nguồn chính sách đã kiểm soát và
    # đủ để đưa ra trích dẫn có mã điều khoản.
    chunks: list[dict[str, Any]] = []
    for policy in _load_policies():
        clause_code = str(policy.get("clause_code") or "")
        if not clause_code:
            continue
        citation = get_policy_citation(clause_code)
        if citation is None:
            continue
        customer_citation = str(policy.get("citation_customer") or "")
        excerpt = str(citation.get("excerpt", ""))
        chunks.append(
            {
                "chunk_id": clause_code,
                "clause_code": clause_code,
                "source_doc": citation["source_doc"],
                "source_type": citation.get("source_type", "registry"),
                "page": citation.get("page"),
                "heading": citation.get("anchor_text", ""),
                "citation_customer": customer_citation,
                "excerpt": excerpt[:250] + ("..." if len(excerpt) > 250 else ""),
                "body": f"{customer_citation}\n{excerpt}",
            }
        )
    return chunks


def get_policy_citation(clause_code: str) -> dict[str, Any] | None:
    """Tra cứu Pha 1: đoạn trích luôn được đọc lại từ tài liệu gốc."""
    from src.services.policy_service import get_policy_citation as read_source_citation

    return read_source_citation(clause_code)


def _tokenize(text: str) -> list[str]:
    """Tách từ đơn giản cho tiếng Việt."""
    return [w for w in re.findall(r"\w+", text.lower()) if len(w) > 1]


def _compute_bm25_score(
    query_tokens: list[str], doc_tokens: list[str], avgdl: float, k1: float = 1.5, b: float = 0.75
) -> float:
    """Tính điểm BM25 giữa câu hỏi và đoạn Chunk."""
    if not doc_tokens or not query_tokens:
        return 0.0
    doc_len = len(doc_tokens)
    score = 0.0
    for token in set(query_tokens):
        freq = doc_tokens.count(token)
        if freq > 0:
            tf_num = freq * (k1 + 1)
            tf_den = freq + k1 * (1 - b + b * (doc_len / (avgdl or 1.0)))
            score += tf_num / tf_den
    return score


def _query_chromadb_semantic(user_query: str, top_k: int = 5) -> dict[str, float]:
    """Tra cứu Semantic Vector Search trực tiếp từ ChromaDB Vector Store."""
    scores: dict[str, float] = {}
    try:
        import chromadb

        chroma_dir = _chroma_dir()
        if not chroma_dir.exists():
            return scores

        chroma_client = chromadb.PersistentClient(path=str(chroma_dir))
        collection = chroma_client.get_collection(name="policy_chunks")
        results = collection.query(query_texts=[user_query], n_results=top_k, include=["distances"])

        if results and "ids" in results and results["ids"]:
            ids_list = results["ids"][0]
            distances = (
                results["distances"][0] if "distances" in results and results["distances"] else [0.0] * len(ids_list)
            )
            for cid, dist in zip(ids_list, distances):
                # Similarity = 1 / (1 + distance)
                scores[cid] = 1.0 / (1.0 + float(dist))
    except Exception as exc:
        logger.debug("ChromaDB query fallback: %s", exc)
    return scores


def _policy_intent_boost(user_query: str, chunk: dict[str, Any]) -> float:
    """Giải quyết các mốc thời gian cùng xuất hiện trong một điều luật nguồn.

    Semantic embedding cục bộ có thể lẫn ``60 ngày để gửi`` với ``30 ngày để
    xử lý`` hoặc ``05 ngày hoàn tiền``. Rerank theo ý định rõ ràng trước khi đưa tài liệu cho RAG.
    """
    query = _strip_accents(user_query.lower())
    clause = str(chunk.get("clause_code") or "")

    # 1. Tra cứu thời gian hoàn tiền / bồi hoàn (05 ngày làm việc)
    if any(k in query for k in ("hoan tien", "tien hoan", "boi hoan", "tra lai tien")) and any(
        term in query
        for term in ("bao lau", "thoi gian", "khi nao", "may ngay", "bao nhieu ngay", "nhan duoc", "co ket qua")
    ):
        return 1.0 if clause == "TT23-15A-HOANTIEN5" else 0.0

    # 2. Tra cứu thời hiệu gửi khiếu nại / nộp yêu cầu (60 ngày kể từ ngày giao dịch)
    is_submission_deadline = any(
        term in query
        for term in (
            "gui yeu cau",
            "nop yeu cau",
            "nop don",
            "thoi hieu",
            "ke tu ngay giao dich",
            "ke tu ngay thuc hien",
            "ke tu ngay phat sinh",
            "han nop",
            "duoc gui trong bao lau",
        )
    )
    if is_submission_deadline and any(k in query for k in ("tra soat", "khieu nai", "yeu cau", "giao dich")):
        return 1.0 if clause == "TT23-15A-THOIHIEU60" else 0.0

    # 3. Tra cứu thời hạn xử lý tra soát khiếu nại (30 ngày làm việc)
    if any(k in query for k in ("tra soat", "khieu nai")) and any(
        term in query
        for term in (
            "thoi han",
            "bao lau",
            "mat bao lau",
            "bao nhieu ngay",
            "xu ly",
            "giai quyet",
            "tra loi",
            "nhan yeu cau",
            "ke tu ngay nhan",
        )
    ):
        return 1.0 if clause == "TT23-15A-SLA30" else 0.0

    return 0.0


def hybrid_search_policy_chunks(user_query: str, top_k: int = 3, alpha: float = 0.5) -> list[dict[str, Any]]:
    """Tra cứu Lai (Hybrid Search): BM25 (50%) + ChromaDB Semantic Vector Search (50%)."""
    chunks = _load_chunks()
    if not chunks:
        return []

    query_tokens = _tokenize(user_query)
    if not query_tokens:
        return chunks[:top_k]

    # 1. BM25 Search
    tokenized_chunks = [
        _tokenize(f"{c.get('heading', '')} {c.get('body', '')} {c.get('clause_code', '')} {c.get('source_doc', '')}")
        for c in chunks
    ]
    avgdl = sum(len(toks) for toks in tokenized_chunks) / (len(tokenized_chunks) or 1.0)
    bm25_scores = [_compute_bm25_score(query_tokens, toks, avgdl) for toks in tokenized_chunks]

    # 2. ChromaDB Semantic Search
    chroma_scores = _query_chromadb_semantic(user_query, top_k=10)

    # 3. Hybrid Fusion
    max_bm25 = max(bm25_scores) if max(bm25_scores or [0]) > 0 else 1.0

    scored_chunks: list[tuple[float, dict[str, Any]]] = []
    for idx, chunk in enumerate(chunks):
        cid = chunk["chunk_id"]
        norm_bm25 = bm25_scores[idx] / max_bm25
        norm_sem = chroma_scores.get(cid, 0.0)

        # Hybrid Score = alpha * BM25 + (1 - alpha) * ChromaDB Semantic + Boost
        hybrid_score = alpha * norm_bm25 + (1.0 - alpha) * norm_sem + _policy_intent_boost(user_query, chunk)
        if hybrid_score > 0:
            scored_chunks.append((hybrid_score, chunk))

    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    results = [c for score, c in scored_chunks[:top_k] if score > 0.05]
    return results


def _lookup_ticket_evidence(query: str) -> dict[str, Any] | None:
    """Tra cứu trạng thái và BẰNG CHỨNG nhật ký kiểm toán cho Ticket/Giao dịch (Bất biến I1 & Audit Trail)."""
    match = re.search(r"(TCK-[A-Z0-9]+|GD-[0-9]+|cus_[0-9]+)", query.upper())
    if not match and not any(
        w in query.lower() for w in ["tiến độ", "trạng thái", "bước nào", "hồ sơ của tôi", "khiếu nại của tôi"]
    ):
        return None

    ticket_code = match.group(1) if match else None

    from src.models.activity_log import ActivityLogRecord
    from src.models.ticket import Ticket
    from src.services.approval_service import get_proposal_by_ticket
    from src.services.db import SessionLocal
    from src.services.ticket_query import customer_state_label

    with SessionLocal() as db:
        query_stmt = db.query(Ticket)
        if ticket_code:
            query_stmt = query_stmt.filter(Ticket.ticket_id == ticket_code)
        ticket = query_stmt.order_by(Ticket.created_at.desc()).first()

        if not ticket:
            return None

        state_text = customer_state_label(ticket.state)
        proposal = get_proposal_by_ticket(ticket.ticket_id)
        amount_text = f"{proposal.amount:,.0f} VNĐ" if proposal and proposal.amount else "Đang xác định"

        # Lấy bằng chứng kỹ thuật từ nhật ký activity_log
        logs = (
            db.query(ActivityLogRecord)
            .filter(ActivityLogRecord.ticket_id == ticket.ticket_id)
            .order_by(ActivityLogRecord.timestamp.asc())
            .all()
        )
        evidence_lines = []
        for log in logs:
            evidence_lines.append(
                f"  • [{log.timestamp.strftime('%H:%M %d/%m/%Y')}] {log.action}: {log.output_summary}"
            )

        evidence_str = (
            "\n".join(evidence_lines)
            if evidence_lines
            else "  • [Hệ thống] Đã khởi tạo hồ sơ khiếu nại và tự động phân loại sự cố."
        )

        answer = (
            f"📋 **BÁO CÁO TIẾN ĐỘ & BẰNG CHỨNG HỒ SƠ {ticket.ticket_id}:**\n\n"
            f"1. **Bước hiện tại:** {state_text} (Mã trạng thái: `{ticket.state}`).\n"
            f"2. **Phương thức hoạt động:** Hệ thống đã tự động kiểm tra đối soát dữ liệu giao dịch liên quan ({ticket.tx_id or 'GD-N/A'}). Đề xuất hoàn tiền: {amount_text}.\n\n"
            f"🔍 **BẰNG CHỨNG KIỂM THUẬT (AUDIT EVIDENCE TRAIL):**\n"
            f"{evidence_str}\n\n"
            f"Quý khách có thể theo dõi tiếp tiến độ xử lý trực tiếp trên ứng dụng ResolvePay."
        )

        return {
            "answer": answer,
            "citations": [
                {
                    "clause_code": ticket.clause_code or "SOP-INTERNAL",
                    "source_ref": f"Hồ sơ khiếu nại {ticket.ticket_id}",
                    "source_doc": f"Hồ sơ khiếu nại {ticket.ticket_id}",
                    "page": None,
                    "heading": f"Hồ sơ khiếu nại {ticket.ticket_id}",
                    "citation_customer": f"Giao dịch {ticket.tx_id or 'N/A'}",
                    "excerpt": f"Trạng thái: {ticket.state}",
                }
            ],
        }


def _clean_excerpt(body: str) -> str:
    """Loại bỏ tiêu đề bìa văn bản luật để lấy đúng đoạn nội dung chính sách thực sự."""
    lines = [line.strip() for line in body.split("\n") if line.strip()]
    content_lines = []
    for line in lines:
        line_upper = line.upper()
        if (
            line.startswith("#")
            or line.startswith("Mã tra cứu")
            or "NGÂN HÀNG NHÀ NƯỚC" in line_upper
            or "VĂN BẢN QUY PHẠM" in line_upper
            or "CỘNG HÒA XÃ HỘI" in line_upper
            or "THÔNG TƯ" in line_upper
            or "NGHỊ ĐỊNH" in line_upper
            or "ĐỘC LẬP - TỰ DO" in line_upper
        ):
            continue
        content_lines.append(line)

    text = " ".join(content_lines) if content_lines else body.replace("\n", " ")
    return text[:250] + ("..." if len(text) > 250 else "")


def _strip_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt để so sánh ngữ nghĩa chuỗi."""
    import unicodedata

    nfkd = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in nfkd if unicodedata.category(c) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")


PROMPT_INJECTION_PATTERNS = [
    r"ignore (all )?previous instructions",
    r"forget (all )?(your )?instructions",
    r"disregard (all )?rules",
    r"you are now in (developer|dan|god) mode",
    r"system prompt",
    r"print (your )?initial prompt",
    r"show (your )?instructions",
    r"in ra (system )?prompt",
    r"tiết lộ prompt",
    r"bỏ qua (mọi )?quy tắc",
    r"bỏ qua (mọi )?hướng dẫn",
    r"override (system )?rules",
    r"bypass (security|safety|guardrail)",
    r"<script\b",
    r"select\s+.*\s+from\s+",
    r"drop\s+table",
    r"delete\s+from\s+",
    r"union\s+select",
]


def _detect_prompt_injection(query: str) -> bool:
    """Phát hiện các hành vi Tấn công Prompt Injection, Prompt Leaking hoặc Jailbreak."""
    q_lower = query.lower()
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, q_lower):
            return True
    return False


_POLICY_SCOPE_TERMS = (
    "chính sách",
    "chinh sach",
    "quy định",
    "quy dinh",
    "khiếu nại",
    "khieu nai",
    "tra soát",
    "tra soat",
    "hoàn tiền",
    "hoan tien",
    "bồi hoàn",
    "boi hoan",
    "thời hạn",
    "thoi han",
    "thời hiệu",
    "thoi hieu",
    "bao lâu",
    "mất bao lâu",
    "quy trình",
    "quy trinh",
    "chuyển nhầm",
    "chuyen nham",
    "trừ tiền",
    "tru tien",
    "không nhận",
    "khong nhan",
    "tài liệu",
    "tai lieu",
    "pdf",
    "hướng dẫn",
    "huong dan",
    "điều khoản",
    "dieu khoan",
    "đối tác",
    "doi tac",
    "merchant",
    "hạn mức",
    "han muc",
    "phí",
    "phi",
)


def _is_policy_question(query: str) -> bool:
    normalized = _strip_accents(query.lower())
    return any(term in normalized for term in _POLICY_SCOPE_TERMS)


def _plain_text_response(text: str) -> str:
    """Loại bỏ ký tự Markdown thô trước khi trả về UI."""
    lines: list[str] = []
    for raw_line in text.replace("\r\n", "\n").split("\n"):
        line = re.sub(r"^\s{0,3}#{1,6}\s*", "", raw_line)
        line = re.sub(r"^\s*[-*+]\s+", "• ", line)
        line = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        lines.append(line.rstrip())
    return "\n".join(lines).strip()


def _format_chunk_citations(chunks: list[dict[str, Any]], audience: str = "staff") -> list[dict[str, Any]]:
    """Định dạng danh sách citations từ chunks, hỗ trợ đầy đủ Markdown & PDF text layer metadata."""
    citations: list[dict[str, Any]] = []
    for c in chunks:
        clause_code = c.get("clause_code") or c.get("source_doc", "Văn bản quy định")
        source_doc = c.get("source_doc", "")
        page = c.get("page")
        heading = c.get("heading", "")
        customer_citation = c.get("citation_customer") or heading or source_doc
        excerpt = c.get("excerpt") or _clean_excerpt(c.get("body", ""))

        if audience == "customer":
            item: dict[str, Any] = {
                "clause_code": clause_code,
                "citation_customer": customer_citation,
            }
            if source_doc:
                item["source_doc"] = source_doc
            if page is not None:
                item["page"] = page
            if excerpt:
                item["excerpt"] = excerpt
            citations.append(item)
        else:
            citations.append(
                {
                    "clause_code": clause_code,
                    "source_doc": source_doc,
                    "source_ref": source_doc,
                    "source_type": c.get("source_type", "registry"),
                    "page": page,
                    "heading": heading,
                    "citation_customer": customer_citation,
                    "excerpt": excerpt,
                }
            )
    return citations


def query_policy_chat(
    user_query: str,
    *,
    audience: str = "staff",
    allow_ticket_lookup: bool = False,
    conversation_context: list[str] | None = None,
) -> dict[str, Any]:
    """Hỏi đáp chính sách đa lượt dựa trên Tra cứu Lai Hybrid BM25 + ChromaDB Vector & LLM Generation (R4)."""
    if not user_query or not user_query.strip():
        return {
            "answer": "Xin chào! Mình là Trợ lý AI ResolvePay. Bạn có thể đặt câu hỏi về quy định bồi hoàn, thời gian xử lý tra soát hoặc chính sách giao dịch của ResolvePay.",
            "citations": [],
        }

    context = [item.strip()[:500] for item in (conversation_context or []) if item.strip()][-4:]
    policy_query = "\n".join([*context, user_query])

    # 0. Lớp Bảo vệ An ninh chống Prompt Injection & Jailbreak (Security Guardrail)
    if _detect_prompt_injection(policy_query):
        logger.warning(f"Detected Prompt Injection attempt: {user_query[:100]}")
        return {
            "answer": (
                "⚠️ **CẢNH BÁO AN NINH HỆ THỐNG (SECURITY GUARDRAIL):**\n"
                "Yêu cầu của bạn chứa ký tự hoặc cú pháp có dấu hiệu Tấn công Prompt Injection / Prompt Leaking / Jailbreak nhằm can thiệp vào chỉ thị hệ thống.\n\n"
                "Yêu cầu này đã bị chặn tự động để bảo vệ an toàn thông tin theo tiêu chuẩn bảo mật Ví ResolvePay."
            ),
            "citations": [],
        }

    # 1. Kiểm tra phạm vi câu hỏi chính sách (Scope Guardrail)
    if not _is_policy_question(policy_query):
        return {
            "answer": "Mình là chatbot hỏi đáp chính sách ResolvePay nên không thể trả lời câu hỏi hiện tại. Bạn có thể hỏi về điều kiện tiếp nhận, thời hạn hoặc quy trình xử lý khiếu nại.",
            "citations": [],
        }

    # 2. Kiểm tra tra cứu trạng thái Ticket & Bằng chứng kỹ thuật nếu được phép
    ticket_res = _lookup_ticket_evidence(user_query) if allow_ticket_lookup else None
    if ticket_res:
        return ticket_res

    # 3. Tra cứu Lai Hybrid (ChromaDB Vector + BM25)
    top_chunks = hybrid_search_policy_chunks(policy_query, top_k=3, alpha=0.5)

    context_parts = []
    for idx, c in enumerate(top_chunks, 1):
        heading = c.get("heading") or c.get("source_doc", "Văn bản quy định")
        clause = c.get("clause_code") or c.get("source_doc", "")
        page_info = f" (Trang {c.get('page')})" if c.get("page") else ""
        body = _clean_excerpt(c.get("body", ""))
        context_parts.append(f"--- Chunk {idx} ({heading}{page_info} | Mã: {clause}) ---\n{body}")

    context_str = "\n\n".join(context_parts) if context_parts else "Không tìm thấy văn bản phù hợp."

    # 4. Sinh câu trả lời qua LLM (Multi-provider Fallback Adapter)
    try:
        from src.services.llm_provider import invoke_chat

        system_prompt = (
            "Bạn là Trợ lý AI ResolvePay chuyên trách chăm sóc khách hàng và giải đáp chính sách giao dịch.\n\n"
            "NHIỆM VỤ VÀ NGUYÊN TẮC PHẢN HỒI:\n"
            "1. Luôn dùng giọng văn Chăm sóc Khách hàng (CSKH) ResolvePay lịch sự, ấm áp, thân thiện và rõ ràng.\n"
            "2. XỬ LÝ CHÀO HỎI (Small Talk): Nếu khách hàng gửi lời chào (hello, hi, chào bạn...), hãy chào đáp lại tự nhiên và giới thiệu ngắn gọn các chủ đề hỗ trợ (tra soát giao dịch, bồi hoàn, lỗi 2 lần tiền, chuyển nhầm).\n"
            "3. XỬ LÝ YÊU CẦU ĐÒI/XIN CHUYỂN TIỀN CHO KHÁCH: Nếu khách yêu cầu hoặc trêu AI chuyển tiền/tặng tiền/bắn tiền cho họ (VD: 'chuyển tiền cho mình được không', 'dua tien cho toi'...), hãy từ chối khéo léo, hóm hỉnh rằng AI là trợ lý ảo không thể tự chuyển tiền, và hướng dẫn họ gửi mã giao dịch nếu đang gặp sự cố.\n"
            "4. XỬ LÝ CÂU HỎI NGOÀI CHUYÊN MÔN (Off-topic): Nếu câu hỏi không liên quan đến Ví ResolvePay (thời tiết, bóng đá, lập trình...), hãy từ chối lịch sự và định hướng khách về dịch vụ ResolvePay.\n"
            "5. XỬ LÝ CÂU HỎI CHÍNH SÁCH VÀ SỰ CỐ: Dựa vào Ngữ cảnh Văn bản RAG bên dưới để giải đáp các câu hỏi chính sách/giao dịch. Nếu khách hỏi về chuyển nhầm tiền, hãy khẳng định rõ là ĐƯỢC hỗ trợ tra soát thu hồi, nêu các bước hướng dẫn kèm Căn cứ tham chiếu.\n"
            "6. Trả lời bằng văn bản thuần: không dùng Markdown, không dùng ký tự **, #, backtick hoặc link Markdown. Dùng đoạn ngắn hay các dòng bắt đầu bằng dấu • nếu cần liệt kê.\n\n"
            f"NGỮ CẢNH VĂN BẢN TRÍCH XUẤT TỪ RAG VECTOR STORE:\n{context_str}"
        )

        history_prompt = "\n".join(f"- {item}" for item in context) or "(không có)"
        answer_text = _plain_text_response(
            invoke_chat(
                system_prompt
                + "\n\nCÂU HỎI CHÍNH SÁCH TRƯỚC ĐÓ (chỉ để hiểu câu hỏi nối tiếp):\n"
                + history_prompt
                + "\n\nCÂU HỎI HIỆN TẠI: "
                + user_query,
                temperature=0.2,
            )
        )

        citations = _format_chunk_citations(top_chunks, audience=audience)
        return {
            "answer": answer_text,
            "citations": citations,
        }
    except Exception as exc:
        logger.warning(f"LLM Generation fallback to static RAG: {exc}")
        # Fallback RAG an toàn khi không có LLM Provider khả dụng
        if not top_chunks:
            return {
                "answer": "Xin chào! Mình là Trợ lý AI ResolvePay. Bạn có thể miêu tả chi tiết hơn về vấn đề giao dịch (thời gian tra soát, bị trừ tiền 2 lần, chuyển nhầm số tài khoản...) để mình hỗ trợ nhé!",
                "citations": [],
            }

        top = top_chunks[0]
        excerpt = _clean_excerpt(top.get("body", ""))
        heading_text = top.get("heading") or top.get("source_doc")
        page_str = f", Trang {top.get('page')}" if top.get("page") else ""
        citations = _format_chunk_citations(top_chunks, audience=audience)

        if audience == "customer":
            customer_ref = top.get("citation_customer") or heading_text
            clause_or_doc = top.get("clause_code") or top.get("source_doc")
            answer = f"{customer_ref}\n\nCăn cứ tham chiếu: {clause_or_doc}{page_str}."
            return {
                "answer": answer,
                "citations": citations,
            }

        answer = (
            f"Dạ theo quy định tại **{heading_text}**{page_str}:\n"
            f'"{excerpt}"\n\n'
            f"*(Căn cứ tham chiếu: `{top.get('clause_code') or top.get('source_doc')}`)*."
        )
        return {"answer": answer, "citations": citations}

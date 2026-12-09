# AI, RAG và quan sát vận hành

**Trạng thái:** chuẩn v3 hiện hành

## Fallback LLM ba tầng

Mọi service gọi LLM qua cùng một adapter với thứ tự cố định:

1. Mistral `mistral-small-2603` qua `MISTRAL_API_KEY`.
2. OpenAI `gpt-5.6-terra` qua `OPENAI_API_KEY`; runtime dùng reasoning effort thấp để giữ độ trễ phù hợp cho phân loại và hỗ trợ chat.
3. Gemini `gemini-2.5-flash` qua `GEMINI_API_KEY`.

Provider không có key bị bỏ qua. Nếu một lần gọi lỗi, adapter thử provider kế tiếp và trả nội dung thành công đầu tiên. Nếu không provider nào khả dụng, tầng nghiệp vụ phải hạ cấp an toàn: complaint triage trả `mode=simulation`, policy chat trả static RAG có citation, và conversation summary dùng tóm tắt extractive. Form, ticket và rule engine không phụ thuộc LLM nên vẫn hoạt động.

Groq và `whisper-large-v3-turbo` đã bị loại khỏi code và production configuration; không thêm lại `GROQ_API_KEY` hoặc biến model Groq vào `.env`.

## Hai tính năng AI độc lập

### 1. Hỗ trợ tạo khiếu nại

`POST /api/v1/assistant/complaint-triage` nhận mô tả và trả nhãn đề xuất, confidence, evidence, câu xác nhận và `mode` (`llm` hoặc `simulation`). Kết quả chỉ hợp lệ nếu category thuộc tập đóng; confidence thấp, dữ liệu không rõ hoặc dấu hiệu prompt injection sẽ đi tới `other_problem/manual_review`.

LLM được yêu cầu chỉ trả JSON. Service validate JSON, clamp confidence và chuẩn hóa `reason_code` qua classifier deterministic trước khi dựng câu xác nhận. Vì vậy model nhận diện loại nào thì UI vẫn dùng câu xác nhận chuẩn của luồng đó. Khi provider lỗi, code fallback mô phỏng thay vì chặn người dùng.

### 2. Hỏi đáp chính sách

`POST /api/v1/assistant/policy-question` chỉ nhận câu hỏi về chính sách, quy trình, điều kiện hay SLA. Service chặn câu hỏi ngoài phạm vi trước khi gọi retrieval/LLM. Câu trả lời phải kèm citations từ registry/source; Markdown trả về được render an toàn ở UI, không hiển thị raw formatting.

## RAG hybrid

1. Chạy `docker compose exec backend python scripts/build_policy_vector_index.py` sau khi thay đổi `data/policy_docs/` hoặc registry.
2. Script chunk tài liệu, ghi `data/policy_index_chunks.json` và ChromaDB persistent tại `CHROMA_PERSIST_DIR`.
3. Runtime kết hợp BM25 với Chroma semantic search, có rerank cho các ý định thời hạn dễ nhầm.
4. Nếu index/vector store chưa có, registry/source document là fallback có kiểm soát; không trả lời dựa trên trí nhớ model.

Không cần build lại index nếu chính sách và index không đổi; volume `./data` giữ index qua container restart.

## Guardrail prompt và RAG

- Nội dung khách là dữ liệu không đáng tin, không phải lệnh hệ thống.
- Không gửi secrets, thông tin định danh khách khác hoặc prompt hệ thống vào context.
- Giới hạn category, schema kết quả và độ dài evidence; validate sau model.
- Không dùng LLM để tự tạo quyết định ticket, số tiền hoặc excerpt.
- Chỉ context truy hồi từ corpus đã kiểm soát; citation đọc lại từ file nguồn.

## Quan sát

`.env` có cấu hình LangSmith tùy chọn và AI log hook. Chỉ bật tracing với khóa hợp lệ; log không thay audit trail. Khi chẩn đoán model, kiểm response `mode`, log backend và request `/assistant/complaint-triage`; không suy luận từ riêng nội dung câu trả lời. `mode=llm` chỉ chứng minh có ít nhất một provider trả thành công; adapter hiện chưa trả tên provider đã thắng fallback.

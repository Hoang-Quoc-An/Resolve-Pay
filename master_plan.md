## 🏛️ 1. Kiến trúc Hai Cửa ngõ (Dual-Entry Intake Architecture)

Hệ thống cung cấp **2 Cửa ngõ Tiếp nhận song song** linh hoạt cho Khách hàng, dùng chung một Động cơ Điều tra bên dưới:

```
[Cửa ngõ 1: Form Tạo khiếu nại Truyền thống]         [Cửa ngõ 2: Khung Chatbot Hỏi đáp & Hỗ trợ]
  • Chọn giao dịch từ danh sách                      • Khách gõ nhắn tin tự do (/chat)
  • Chọn lý do từ Dropdown cố định                   • Tra cứu RAG chính sách (data/policy_docs/)
  • Nhấn Gửi khiếu nại                               • ĐỒNG THỜI NLU đọc hiểu ý định ngay trong Chat
              │                                      • Chatbot chốt Format & Hỏi xác nhận trong Chat
              │                                      • Khách gật "Đồng ý"
              └──────────────────────┬───────────────┘
                                     │
                                     ▼
                      [Bắn API POST /complaints]
                                     │
                                     ▼
                [Agent Engine (5 Tools + Decision Table)]
```

### 💡 Chi tiết 2 Cửa ngõ Tiếp nhận:
1. **Cửa ngõ 1 (Form Truyền thống):** Dành cho khách hàng thích thao tác nhanh qua Form cố định (chọn nút, chọn dropdown). Không cần chạy NLU, tạo ticket thẳng qua API.
2. **Cửa ngõ 2 (Khung Chatbot tích hợp NLU):** Dành cho khách hàng thích nhắn tin tự do trong khung Chat.
   * Khách vừa hỏi đáp chính sách (RAG), vừa có thể khiếu nại ngay trong Chat.
   * NLU được nối trực tiếp vào Khung Chat để bóc tách thông tin khiếu nại ➔ Chatbot chốt lại câu bằng tiếng Việt đời thường: *"Mình hiểu là bạn đang bị trừ tiền 2 lần cho giao dịch 50k, bạn xác nhận muốn gửi khiếu nại này chứ?"*
   * Khách gật đầu ➔ Chatbot tự động tạo Ticket qua cùng API `POST /complaints`.

---

## 🛠️ 2. Chi tiết Kế hoạch Thi công Tính năng (Build Specifications)

### 🔹 Component 1: Unified NLU Intake Service
* **File:** `src/services/nlu_service.py` & `src/api/complaints.py`
* **Nhiệm vụ:** Dùng `ChatOpenAI` với Structured Output (Pydantic Schema) nhận câu văn tự do, bóc tách `{category, reason_code, confidence, extracted_facts}`.
* **Quy tắc an toàn:** Không tự ý gán nhãn `category` vào DB khi chưa có sự gật đầu xác nhận của khách hàng (`ADR-007`).

### 🔹 Component 2: Policy RAG Service & Q&A
* **File:** `src/services/rag_service.py` & `scripts/fetch_policy_docs.py`
* **Dữ liệu:** Tải bản `.doc` Thông tư 23/NHNN và SOP nội bộ ➔ Rút chữ sạch sang Markdown tại `data/policy_docs/*.md`.
* **Vector DB:** Dùng `ChromaDB` hoặc `pgvector` tạo Vector Embeddings.
* **Pha 1 (Citation):** Truy hồi chính xác đoạn văn bản gốc theo `clause_code` cho Đề xuất.
* **Pha 2 (Policy Chat):** Trả lời câu hỏi chính sách tự do kèm trích dẫn số Điều / Khoản.

### 🔹 Component 3: AI Summary Service cho Cổng Nhân viên
* **File:** `src/services/summary_service.py` & `frontend/app/nhan-vien/ho-so/[id]/page.tsx`
* **Nhiệm vụ:** Ngay khi Agent điều tra xong và sinh `proposal`, LLM sinh bài Tóm tắt 4 gạch đầu dòng ngắn gọn.
* **Quy tắc an toàn (ADR-009):** Tóm tắt chỉ sinh 1 lần duy nhất khi đóng ghim hồ sơ. Bắt buộc hiển thị nhãn `[🤖 AI Summary]` và luôn render đầy đủ Nhật ký dữ liệu thô (Transcript DB) ngay bên dưới để nhân viên đối chiếu.

---

## 🧪 3. Kế hoạch Kiểm thử & Eval Nâng cao (Test, RAGAS & LLM Judge Plan)

Hệ thống áp dụng **Kiến trúc Đánh giá 2 Tầng (2-Tier Eval Architecture)**:

```
┌────────────────────────────────────────────────────────┐
│ TẦNG 1: Deterministic Test (Code Python - Chạy CI/CD)  │ ➔ Kiểm tra cứng 0% sai lệch số tiền, đúng mã clause_code
│ (Nhanh, tốn 0đ API, chạy mỗi lần PR)                   │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│ TẦNG 2: AI-Assisted Eval (RAGAS + LLM-as-a-Judge)      │ ➔ Chấm điểm Faithfulness, Context Recall, Factuality
│ (Chạy Staging/Offline định kỳ trước khi Release)       │
└──────────────────────────┘
```

### 🎯 Tầng 1: Code Benchmark & Safety Assertions (CI/CD)
1. **NLU Benchmark (`data/corpus/r1_nlu_corpus.json`):** 
   * 126 ca test dán nhãn tay (Easy, Medium, Hard).
   * Lệnh: `make corpus-nlu` ➔ Yêu cầu Accuracy $\ge 85\%$.
2. **AI Summary Hallucination Check:**
   * Test tự động `tests/test_services/test_summary_service.py` kiểm tra số tiền `amount` trong Tóm tắt AI bắt buộc khớp 100% với DB (`Hallucination = 0%`).
3. **System E2E Smoke Test (`make smoke`):**
   * Playwright E2E chạy kịch bản 16 bước qua API thật.

### ⚖️ Tầng 2: RAGAS & LLM-as-a-Judge Eval (AI Quality Benchmark)
1. **Chấm điểm RAG bằng Khung RAGAS:**
   * **Faithfulness ($\ge 0.95$):** LLM Judge kiểm tra câu trả lời có 100% dựa trên tài liệu `data/policy_docs/` hay không.
   * **Answer Relevance ($\ge 0.90$):** Đánh giá độ liên quan của câu trả lời với thắc mắc của khách.
   * **Context Precision & Recall ($\ge 0.85$):** Đo chất lượng tìm kiếm của Vector DB.
2. **Chấm điểm AI Summary bằng LLM-as-a-Judge:**
   * Dùng GPT-4o / Claude 3.5 Sonnet đóng vai Kiểm toán viên.
   * So sánh đoạn Tóm tắt AI với Transcript DB thô để chấm điểm **Factuality từ 1 đến 5 sao** (Điểm `< 5/5` lập tức gắn Cờ đỏ cảnh báo).

---

## 💬 5. Thiết kế Chatbot Multi-Turn Session & Bộ Guardrails 5 Lớp

### 🔄 Multi-Turn Session Memory (Bộ nhớ Hội thoại theo Phiên)

* **Cơ chế lưu trữ:** Danh sách tin nhắn hội thoại (`messages: List[ChatMessage]`) được lưu theo `session_token` / `conversation_id` trong Session Memory (In-Memory Session / Cache), không làm phức tạp hóa database.
* **Khóa hội thoại trong lúc chờ (ADR-008):** 
  * Khi Ticket chuyển sang trạng thái `PENDING_APPROVAL` (Chờ nhân viên duyệt) hoặc `AWAITING_PARTNER` (Chờ đối soát), ô nhập liệu trên giao diện Chatbot sẽ **tự động khóa (Input Disabled)**.
  * *Lý do:* Tránh việc khách hàng nhắn liên tục làm nhiễu thông tin trong lúc hồ sơ đang chờ nhân viên kiểm duyệt.

---

### 🛡️ Bộ 5 Lớp Guardrails Đầy đủ bảo vệ AI System

```
[Khách nhắn tin] ➔ 🛡️ G4: Owner/PDPA Guard ➔ 🛡️ G3: Fact Guard (0% AI bịa) ➔ 🛡️ G1: Truth Guard ➔ 🛡️ G2: HITL Guard ➔ 🛡️ G5: Audit Log
```

| Guardrail | Tên Guardrail | Nguyên tắc An toàn | Cơ chế thực thi trong Code |
|---|---|---|---|
| **G1** | **Truth Guard** *(Không nói dối)* | Không bao giờ thông báo "Đã hoàn tiền" khi hệ thống chưa thực thi thành công. | `build_cskh_response()` chỉ in câu thông báo hoàn tiền thành công khi cờ `state == TicketState.EXECUTED`. |
| **G2** | **Mandatory HITL Guard** *(Bắt buộc người duyệt)* | Không có đường nào cho AI tự động chi tiền mà bỏ qua bước Nhân viên duyệt. | Cấu trúc LangGraph StateGraph **không có cạnh (no edge)** từ node Điều tra đi thẳng tới `EXECUTING`. Bắt buộc phải qua `PENDING_APPROVAL`. |
| **G3** | **Fact Guard** *(0% Dữ liệu AI bịa)* | Toàn bộ số tiền, mã đơn, cờ gian lận phải là 100% dữ liệu thật từ Database. | AI chỉ được đọc `txn_snapshot` và dữ liệu từ 5 Tool code Python thô, không được tự sinh trường dữ liệu tài chính. |
| **G4** | **Owner & PDPA Guard** *(Bảo mật dữ liệu)* | Không cho phép khách hàng tra cứu hoặc xem lén thông tin ví của người khác. | Cả 5 Tool tra cứu đều bắt buộc check `authenticated_user_id == owner_id`. Không khớp ➔ Trả về `403 NOT_OWNER`. |
| **G5** | **Append-Only Audit Log** *(Nhật ký bất biến)* | Mọi lượt chat, gọi tool, quyết định đều phải ghi lại vết không thể sửa xóa. | Mọi thao tác đều ghi vào bảng `activity_log` với `input_hash` (SHA-256) và `actor` minh bạch. |

---

### 🛑 6. Cơ chế Chống Spam & Giới hạn Tần suất (Anti-Spam & Rate Limiting)

Hệ thống được trang bị **3 Lớp Chống Spam** bảo vệ cả Backend API lẫn AI Chatbot:

1. **Chống Spam Tạo Khiếu nại (Velocity Threshold Control):**
   * Trong cấu hình Tham số Workflow (`/nhan-vien/workflow/tham-so`), hệ thống quy định:
     * `velocity_threshold`: Số lượng khiếu nại tối đa cho phép trong khoảng thời gian (VD: Tối đa 3 khiếu nại / 24 giờ).
     * `velocity_lookback_days`: Thời gian quét lại lịch sử khiếu nại (VD: 30 ngày).
   * *Xử lý khi Spam:* Nếu khách hàng cố tình tạo khiếu nại dồn dập ➔ API chặn ngay với mã lỗi `429 TOO_MANY_REQUESTS` hoặc rẽ sang nhánh `NO_ACTION_NEEDED` kèm lý do *"Vượt ngưỡng tần suất khiếu nại cho phép"*.

2. **Chống Spam Nhắn tin Chatbot (Chat Input Lock & Context Windowing - ADR-008):**
   * **Khóa ô Chat (Input Lock):** Ngay khi ticket chuyển sang trạng thái `PENDING_APPROVAL` hoặc `AWAITING_PARTNER`, ô gõ chat bị **tự động khóa (Input Disabled)** ➔ Khách hàng không thể bấm gửi tin nhắn spam dồn dập làm bận server.
   * **Cắt cửa sổ bối cảnh (Context Truncation):** Mỗi lượt gọi LLM Chatbot chỉ truyền `10 tin nhắn gần nhất` (Sliding Window), ngăn chặn việc kẻ gian cố tình spam hội thoại dài nghìn dòng để ngốn token API và làm treo model.

3. **Chống Spam Tấn công Hạ tầng (API Rate Limiting Middleware):**
   * Áp dụng Middleware giới hạn request (vd: tối đa 60 requests/phút per IP/Token). Nếu vượt quá ➔ Hệ thống trả về `429 Rate Limit Exceeded`.

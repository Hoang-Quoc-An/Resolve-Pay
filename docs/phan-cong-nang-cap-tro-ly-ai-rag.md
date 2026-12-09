# Phân công nâng cấp Trợ lý AI và RAG

**Mục tiêu:** biến Trợ lý AI thành hai loại hội thoại bền vững: (1) hỗ trợ tạo khiếu nại theo nhiều lượt, gắn ticket vào chính chat và tự cập nhật kết quả; (2) hỏi đáp chính sách nhiều lượt bằng RAG, có thể đọc thêm PDF có text layer.

**Nguyên tắc chung:** Agent chỉ dùng memory của **đúng `conversation_id` đang xử lý**. Không đưa transcript, tóm tắt, transaction hay kết quả của conversation khác vào prompt hoặc retrieval context.

## Hợp đồng tích hợp chung

| Quy tắc | Yêu cầu |
|---|---|
| Loại hội thoại | `complaint_intake` và `policy_qa`; một conversation chỉ có một mục đích |
| Memory | Lưu message append-only trong DB; runtime chỉ dùng tối đa N lượt gần nhất và state có cấu trúc của chính conversation |
| Quyền | Owner guard cho mọi đọc/ghi; không tìm transaction ngoài customer đang đăng nhập |
| Ticket | Chỉ `complaint_intake` được gắn ticket; tạo ticket phải đi qua API/service tiếp nhận chuẩn |
| Khóa chat | Sau khi gửi ticket, chuyển `LOCKED`; khách xem lại được nhưng không gửi mới. Hook trạng thái ticket tự đẩy kết quả vào chat và chuyển `ENDED` khi có kết quả cuối |
| Chính sách | `policy_qa` vẫn `OPEN` và hỏi nhiều lượt; mỗi lượt đều kiểm scope, truy hồi lại nguồn và trả citation |
| LLM | Chỉ hiểu ngôn ngữ/đề xuất câu hỏi; không tự suy ra `tx_id`, số tiền, trạng thái hoặc tự ghi DB |

## Phân công và ownership file

| Role | Sản phẩm bàn giao | File/thư mục sở hữu chính | Không sửa |
|---|---|---|---|
| **R1** | Hạ tầng conversation bền vững, resume lịch sử và luật pha | `src/models/conversation.py`, migration mới, `src/services/conversation_service.py`, `src/api/conversations.py`, `tests/test_*conversation*` | `src/services/rag_service.py`, `frontend/`, router tích hợp tổng |
| **R2** | Agent intake nhiều lượt, tìm giao dịch và tạo ticket an toàn | `src/services/assistant_intake_service.py` *(mới)*, `src/api/assistant_intake.py` *(mới)*, `src/models/schemas.py`, `tests/test_*assistant_intake*`, `src/api/routes.py` *(owner tích hợp duy nhất)* | Model/conversation service của R1, `rag_service.py`, frontend |
| **R3** | UI Trợ lý AI, resume chat, chọn giao dịch/xác nhận và render Markdown | `frontend/app/tro-ly/page.tsx`, `frontend/app/features/assistant/` *(mới)*, `frontend/lib/api.ts`, `frontend/app/**/*.test.tsx` liên quan | Backend Python, script index RAG |
| **R4** | RAG nhiều lượt và ingestion PDF text layer | `src/services/rag_service.py`, `src/services/pdf_policy_loader.py` *(mới)*, `src/api/policy_conversation.py` *(mới)*, `scripts/build_policy_vector_index.py`, `tests/test_*rag*`, `tests/test_*pdf*` | Model/conversation của R1, frontend, `routes.py` |

`src/api/routes.py` là file chung duy nhất: **R2** đăng ký router mới của R2 và R4 sau khi hai router đã có test. Các role khác không sửa file này.

---

## R1 — Conversation persistence và lifecycle

### Phạm vi

1. Mở rộng conversation có trường mục đích/loại an toàn (`complaint_intake` hoặc `policy_qa`) và migration tương ứng.
2. Cung cấp API/service để tạo, đọc và resume conversation gần nhất của chính khách; không trả lịch sử của conversation khác.
3. Bảo đảm `message` append-only, thứ tự `seq` ổn định và owner guard cho mọi endpoint.
4. Với `complaint_intake`, giữ luật `OPEN → LOCKED → ENDED`; `LOCKED`/`ENDED` chặn ghi tin nhắn ở service, không chỉ UI.
5. Cung cấp hàm service cho R2/R4 để append customer/agent/system message trong cùng transaction; không gọi LLM trong R1.

### Tiêu chí nghiệm thu

- Rời trang/mở lại vẫn tải đúng transcript và phase của conversation.
- Customer A không đọc/ghi được conversation của B.
- Ticket chỉ gắn với tối đa một complaint conversation; policy conversation không gắn ticket.
- `EXECUTION_FAILED` không kết thúc complaint conversation.
- Test migration, owner guard, append-only, resume và transition đều có.

## R2 — Intake Agent nhiều lượt và tạo ticket

### Phạm vi

Xây state machine intake: `COLLECTING → SELECTING_TRANSACTION → CONFIRMING → SUBMITTING → LOCKED/CREATED`.

1. Từ message mới, nhận diện category và slots: ngày, số tiền, merchant, mã giao dịch, người nhận/lý do nếu phù hợp.
2. Gọi service/API chỉ đọc để tìm **giao dịch của customer hiện tại**; trả ít ứng viên cần thiết (mã, thời gian, đối tác, số tiền), không để LLM tự tạo `tx_id`.
3. Thiếu slot hoặc có nhiều ứng viên thì đặt câu hỏi/chọn giao dịch. Có một ứng viên vẫn phải hỏi khách xác nhận.
4. Trước khi tạo ticket, hiển thị xác nhận cuối gồm category, reason, giao dịch; chỉ tạo sau hành động xác nhận rõ ràng của khách.
5. Gọi đúng đường tạo complaint/ticket hiện có, không ghi trực tiếp bảng ticket và không tạo API bypass validation/workflow version/audit.
6. Sau thành công, gắn ticket vào conversation, append message tiếp nhận, chuyển `LOCKED`; không điều hướng bắt buộc sang trang theo dõi.
7. Nội dung không rõ, injection, không tìm thấy giao dịch hoặc khách chọn “Vấn đề khác” phải dẫn tới `other_problem/manual_review`, yêu cầu `note` và vẫn xác nhận trước khi gửi.

### Hợp đồng API đề xuất

- `POST /conversations/{id}/intake/turn`: message/text hoặc thao tác chọn ứng viên; trả transcript mới, `intake_state`, candidates và action UI tiếp theo.
- `POST /conversations/{id}/intake/confirm`: xác nhận cuối; trả `ticket_id`, phase `LOCKED` và message hệ thống.

### Tiêu chí nghiệm thu

- Câu “giao dịch ngày 4/8 bị trừ tiền 2 lần” dẫn tới tìm giao dịch, hỏi chọn/xác nhận và tạo đúng một ticket sau xác nhận.
- Refresh/retry không tạo trùng ticket (idempotency key theo confirmation).
- Không có message nào hứa hoàn tiền trước khi ticket có kết quả thật.
- Test unit cho slot/state, test API cho owner, candidate, confirmation, idempotency và manual review.

## R3 — UI hội thoại và trải nghiệm khách hàng

### Phạm vi

1. Tách rõ hai tab/luồng: **Hỗ trợ tạo khiếu nại** và **Tra cứu chính sách**; mỗi tab mở/resume đúng conversation cùng loại.
2. Hiển thị transcript từ backend, loading/error/retry và auto-scroll chỉ khi người dùng đang gần đáy; không làm mất tiêu đề/nút quay lại.
3. Với intake: render câu hỏi slot, danh sách transaction candidate, nút xác nhận/chọn lại/vấn đề khác; không tự submit khi người dùng chỉ gõ text.
4. Khi phase `LOCKED`, giữ nguyên toàn bộ chat, disable composer, hiển thị đang chờ ai/SLA. Poll hoặc refresh conversation phù hợp để nhận message trạng thái mới; `ENDED` hiển thị kết quả và nút tạo conversation mới.
5. Với policy QA: không reset transcript sau mỗi lượt; gửi và hiển thị history của đúng conversation. Render Markdown an toàn, citation/source/page dễ đọc; không dùng `dangerouslySetInnerHTML` với output LLM.
6. Không dùng `sessionStorage` làm nguồn sự thật cho lịch sử hoặc ticket; chỉ có thể dùng tạm cho UI preference.

### Tiêu chí nghiệm thu

- Rời `/tro-ly`, quay lại vẫn xem đúng chat gần nhất và trạng thái ticket.
- Policy chat hỏi hai câu liên tiếp không reset khung; câu thứ hai có thể tham chiếu câu thứ nhất.
- Customer không gửi được message ở `LOCKED`/`ENDED`, kể cả double-click/retry.
- Có component test cho resume, multi-turn policy, candidate selection, locked state và Markdown/citation rendering.

## R4 — RAG nhiều lượt và PDF text layer

### Phạm vi RAG nhiều lượt

1. Nhận context message gần nhất của **một policy conversation** từ R1; giới hạn số lượt/token, không lấy conversation khác.
2. Mỗi lượt kiểm câu hỏi thuộc phạm vi chính sách trước retrieval. Câu ngoài phạm vi trả lời từ chối chuẩn, không gọi LLM tùy tiện.
3. Mỗi lượt chạy retrieval mới (BM25 + Chroma), rerank nếu cần, và trả citation riêng. Không coi câu trả lời lượt trước là nguồn sự thật.
4. Fallback khi LLM/index lỗi phải vẫn trả lời bằng registry/source có citation hoặc thông báo rõ giới hạn; không bịa căn cứ.

### Phạm vi PDF

1. Chỉ index PDF do quản trị đặt trong corpus tin cậy; **không** nhận PDF upload từ khách hàng và **không** làm OCR.
2. Chỉ chấp nhận PDF có text layer. Không trích xuất được text thì đánh dấu/báo lỗi, bỏ qua file khỏi index; không cố suy luận từ ảnh scan.
3. Chunk theo trang và heading khi có; metadata tối thiểu: `source_doc`, `source_type`, `page`, `heading`, `content_hash`, thời điểm/index version.
4. Citation PDF phải hiện tên tài liệu, số trang và excerpt; Markdown giữ citation theo heading/anchor hiện có.
5. Index incremental theo hash: PDF/Markdown không đổi không cần tạo embedding lại. Giữ khả năng build toàn bộ index bằng script Docker hiện có.
6. Thêm dependency PDF tối thiểu, cố định trong requirements và nêu rõ license; không để parser mở network hoặc thực thi nội dung nhúng của PDF.

### Tiêu chí nghiệm thu

- PDF text layer fixture được index và câu hỏi trả đúng citation có page.
- PDF scan/không có text bị bỏ qua có log dễ hiểu, không làm hỏng toàn bộ build index.
- Câu hỏi chính sách nhiều lượt chỉ dùng history của conversation hiện tại.
- Test retrieval/citation, scope guard, fallback, PDF metadata/hash và regression Markdown corpus.

---

## Trình tự tích hợp

1. **R1** merge migration + service/API conversation trước; công bố schema và endpoint.
2. **R4** và **R2** làm song song trên router/service mới, mock contract R1 nếu cần.
3. **R2** đăng ký router R2/R4 trong `src/api/routes.py` sau khi test backend xanh.
4. **R3** tích hợp UI theo API contract đã chốt; không chờ LLM thật để làm giao diện.
5. Cả nhóm chạy `make check`, `make frontend-check`, `make smoke`; bổ sung E2E theo hai luồng intake và policy QA.

## Ngoài phạm vi đợt này

- OCR, PDF scan và upload tài liệu từ người dùng.
- Memory xuyên conversation hoặc hồ sơ người dùng dài hạn cho Agent.
- Tự động quyết định/kích hoạt hoàn tiền.
- Kết nối ngân hàng/merchant thật.

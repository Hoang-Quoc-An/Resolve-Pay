# Phạm vi sản phẩm và các mốc phát triển

**Trạng thái:** tài liệu sống, cập nhật theo mã nguồn đang ở nhánh `develop`
**Áp dụng:** v1–v3 · v3 là trạng thái hiện hành

## Mục tiêu sản phẩm

ResolvePay là bản demo hệ thống tiếp nhận và xử lý khiếu nại giao dịch ví điện tử. Hệ thống tự điều tra trên dữ liệu nội bộ và chỉ tạo **đề xuất**; con người luôn phê duyệt trước khi tiền được ghi sổ.

Ba ràng buộc không được phá:

1. Không có đường tự động từ điều tra/đề xuất tới hoàn tiền.
2. Agent/LLM không tự tạo số tiền, trạng thái hay bằng chứng; dữ liệu đó chỉ đến từ service/tool.
3. Khách hàng chỉ đọc được dữ liệu, ticket và hội thoại của chính mình.

## Phạm vi theo phiên bản

| Phiên bản | Phạm vi được giữ lại | Trạng thái hiện tại |
|---|---|---|
| **v1** | Form khiếu nại, điều tra theo rule, duyệt nhiều cấp, audit trail, khiếu nại lại | Nền tảng vẫn được duy trì |
| **v2** | P2P/merchant, sổ kép, workflow có phiên bản và quản trị thay đổi, mô phỏng lỗi, Playwright/E2E | Phạm vi nghiệp vụ **giữ nguyên** |
| **v3** | Kênh hội thoại, NLU chỉ đề xuất, hồ sơ hội thoại cho nhân viên, RAG chính sách, trợ lý AI tách hai mục đích | Đã triển khai và là chuẩn tài liệu hiện hành |

v3 bổ sung lên v2, không viết lại hoặc thu hẹp phạm vi v2. Các hạng mục ngoài cả v3 gồm OCR, kết nối rail ngân hàng thật và soạn workflow bằng ngôn ngữ tự nhiên.

## v3 hiện hành

### Tiếp nhận khiếu nại

- Form vẫn là đường tiếp nhận chính thức và luôn dùng được khi AI/LLM không sẵn sàng.
- Có năm nhóm tiếp nhận: `chuyen_nham`, `tien_chua_ve`, `tru_tien_hai_lan`, `hoan_tien`, `other_problem`.
- `other_problem` yêu cầu mô tả; ticket đi thẳng `PENDING_HUMAN_REVIEW` để chuyên viên phân loại. Đây là đường nghiệp vụ có chủ đích, không phải lỗi fallback.

### Trợ lý AI

- **Hỗ trợ tạo khiếu nại:** chỉ phân loại trong tập nhãn đóng và yêu cầu khách xác nhận; không tạo ticket, không tự chọn giao dịch, không hứa kết quả.
- **Hỏi đáp chính sách:** chỉ trả lời về chính sách, điều kiện tiếp nhận, thời hạn và quy trình. Câu hỏi ngoài phạm vi bị từ chối rõ ràng.
- Khi không có khóa LLM hoặc provider lỗi, hệ thống hiển thị/hoạt động ở chế độ mô phỏng có rule-based fallback; luồng xác nhận không đổi.

### Hội thoại gắn ticket

Kênh chat lưu transcript append-only. Thread có ba pha `OPEN`, `LOCKED`, `ENDED`; thread bị khóa khi ticket chờ bên khác và không được mở lại sau khi kết thúc. Thông báo trạng thái chỉ được đẩy từ luồng đổi trạng thái ticket, theo đúng ticket và đúng chủ sở hữu.

## Tiêu chí hoàn thành v3

- Trợ lý không thể bỏ qua bước khách xác nhận hoặc tạo ticket trực tiếp.
- Điều khoản chính sách trả về có `clause_code`, nguồn và đoạn trích đọc từ file Markdown gốc.
- RAG không biến câu trả lời sinh bởi LLM thành bằng chứng; câu trả lời chỉ dùng tài liệu truy hồi được.
- Transcript nhân viên xem được gắn đúng ticket, có owner/RBAC guard và không phải bằng chứng thay thế audit trail.
- Docker build được frontend/backend từ một bản clone sạch; CI kiểm lint, kiểu, test, E2E và image.

## Phân công lịch sử và sở hữu hiện tại

| Nhóm công việc | Vai trò lịch sử | Vị trí hiện tại |
|---|---|---|
| Tiếp nhận, NLU, UI chat | R1 | `frontend/app/tro-ly/`, `src/services/assistant_service.py` |
| Vòng đời hội thoại, trạng thái | R2 | `src/services/conversation_service.py`, `src/api/conversations.py` |
| Hồ sơ hội thoại cho nhân viên | R3 | `frontend/app/features/complaints/ConversationEvidence.tsx` |
| Chính sách, trích dẫn, RAG | R4 | `src/services/policy_service.py`, `src/services/rag_service.py` |

Chi tiết nghiệp vụ, kiến trúc và kiểm thử ở các nhóm tài liệu kế tiếp; không dùng các spec theo role cũ làm chuẩn triển khai mới.

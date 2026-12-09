# Chiến lược kiểm thử và nghiệm thu

**Trạng thái:** áp dụng cho mã v3 hiện hành

## Các tầng kiểm thử

| Tầng | Mục tiêu | Lệnh/chỗ chạy |
|---|---|---|
| Unit/service | Rule, ledger, owner guard, conversation, AI fallback | `pytest tests/` |
| API | Auth, schema, RBAC, luồng ticket/proposal | `pytest tests/test_api/` |
| UI | Component và hành vi điều hướng/guard | `cd frontend && npm run test` |
| E2E smoke | HTTP flow không mock | `make smoke` / `scripts/e2e_smoke.py` |
| Build | Lint, typecheck, image phục vụ route | CI |
| Compatibility | Schema/upsert trên PostgreSQL | CI `backend-postgres` |

## Bất biến bắt buộc

1. Hoàn tiền không tự chạy khi chưa có phê duyệt.
2. Ledger cân bằng và số dư đối soát được.
3. Owner/RBAC guard chặn dữ liệu khách khác và quyền vượt cấp.
4. Workflow version của ticket cũ không thay đổi khi activate rule mới.
5. Conversation `LOCKED`/`ENDED` không nhận customer message; `ENDED` không mở lại.
6. Assistant chỉ đề xuất và `other_problem` vào hàng chờ thủ công.
7. Citation/excerpt chính sách lấy từ nguồn, không phải text model hoặc registry placeholder.

## Nghiệm thu v3

- Trợ lý tạo khiếu nại: nhãn đúng phải có câu xác nhận chuẩn; chọn “Vấn đề khác” chuyển sang form với nhãn/mô tả và bắt khách chọn giao dịch.
- RAG chính sách: câu hỏi trong phạm vi trả lời có citation; câu ngoài phạm vi bị từ chối; Markdown hiển thị dễ đọc.
- Hội thoại: transcript/tóm tắt cho nhân viên đúng ticket; trạng thái chờ khóa chat và giải thích SLA; trạng thái kết thúc không báo sai với `EXECUTION_FAILED`.
- Docker: clone sạch có thể build `docker compose up --build -d`; CI image check phát hiện file frontend bị thiếu trong git.

Không assert nguyên văn câu LLM sinh. Assert schema, category, mode, citation, transition và hậu quả nghiệp vụ; điều này làm test bền khi đổi provider/model.

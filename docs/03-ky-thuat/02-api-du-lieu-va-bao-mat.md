# API, dữ liệu và bảo mật

**Trạng thái:** hợp đồng ở mức nhóm; OpenAPI của FastAPI là nguồn endpoint/field chính xác.

## Nhóm API

| Nhóm | Ví dụ đường dẫn |
|---|---|
| Xác thực | `/api/v1/auth/verify`, `/api/v1/auth/staff/login` |
| Ví và giao dịch | `/wallet`, `/wallet/transactions`, `/transfers`, `/payments` |
| Khiếu nại/ticket | `/complaints`, `/tickets/{id}`, `/tickets/{id}/appeal` |
| Phê duyệt | `/approval-queue`, `/proposals/{id}/approve`, `/internal/proposals/{id}/execute` |
| Workflow | `/workflows/*`, `/workflow/versions/*`, `/workflow/params` |
| Chính sách/AI | `/assistant/complaint-triage`, `/assistant/policy-question`, `/policies/search` |
| Hội thoại | `/conversations`, `/conversations/{id}/messages`, `/tickets/{id}/conversation` |

Xem schema thật tại `/docs` khi backend chạy. Không ghi field API lặp lại trong tài liệu để tránh lệch mã nguồn.

## Mô hình dữ liệu cốt lõi

- Identity/wallet: customer, account, staff session.
- Transaction/ledger: transaction, payment intent, ledger entry/journal.
- Khiếu nại: ticket, proposal, approval/audit/decision trace, workflow version.
- Hội thoại: conversation, message, conversation summary.
- Chính sách: policy registry và source document/chunk index.

## Bảo mật và bất biến ở tầng service

- Endpoint cần session JWT/header phù hợp; nhân viên và khách có ranh giới role tách biệt.
- Owner guard áp cho tài nguyên khách, kể cả đường đọc conversation/message.
- `activity_log` và message là append-only.
- Thực thi hoàn tiền kiểm quyền, trạng thái, idempotency và ledger; API/UI không thể bypass service.
- Production từ chối khởi động nếu `AUTH_SECRET_KEY` hoặc `STAFF_PORTAL_PASSCODE` còn giá trị demo.

## Quy ước thay đổi

Khi thêm endpoint/field: cập nhật Pydantic schema, test API, UI consumer và OpenAPI; khi đổi dữ liệu nghiệp vụ: xác định migration/seed, audit impact và workflow version. Không thay đổi trực tiếp database để né luật service.

# Tài liệu dự án ResolvePay

Tài liệu được tổ chức lại theo bốn nhóm để dùng trực tiếp khi phát triển. Chuẩn hiện hành là **v3**; phạm vi nghiệp vụ v1/v2 vẫn được giữ và mô tả trong tài liệu nền tảng. Không dùng các spec theo role/giai đoạn cũ làm nguồn triển khai.

## Đọc theo nhu cầu

| Khi cần | Đọc tài liệu |
|---|---|
| Hiểu phạm vi và điều không được phá | [Phạm vi và mốc phát triển](01-nen-tang/01-pham-vi-va-moc-phat-trien.md) |
| Hiểu kiến trúc, guardrail và quyết định | [Kiến trúc và quyết định](01-nen-tang/02-kien-truc-va-quyet-dinh.md) |
| Sửa luồng khách/ticket/phê duyệt | [Tiếp nhận và xử lý khiếu nại](02-nghiep-vu/01-tiep-nhan-va-xu-ly-khieu-nai.md) |
| Sửa workflow, transaction hoặc ledger | [Giao dịch và workflow](02-nghiep-vu/02-giao-dich-va-workflow.md) |
| Sửa chính sách, chat hoặc RAG | [Chính sách và hội thoại](02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) và [AI/RAG](03-ky-thuat/03-ai-rag-va-quan-sat.md) |
| Thêm dependency/cấu hình | [Tech stack](03-ky-thuat/01-tech-stack.md) |
| Sửa API, schema hoặc quyền | [API, dữ liệu và bảo mật](03-ky-thuat/02-api-du-lieu-va-bao-mat.md) |
| Docker, biến môi trường hay CI | [Triển khai và CI](03-ky-thuat/04-trien-khai-va-ci.md) |
| Viết/chạy test | [Chiến lược và nghiệm thu](04-kiem-thu/01-chien-luoc-va-nghiem-thu.md) |

## Cấu trúc

- `01-nen-tang/`: phạm vi v1–v3, kiến trúc và các quyết định bền vững.
- `02-nghiep-vu/`: ticket, phê duyệt, giao dịch, workflow, chính sách và hội thoại.
- `03-ky-thuat/`: tech stack, API/dữ liệu/RBAC, AI/RAG, Docker và CI.
- `04-kiem-thu/`: chiến lược nghiệm thu, dữ liệu test và quy ước thay đổi.
- `gate_01/`, `gate_02/`: hồ sơ bàn giao lịch sử, giữ nguyên.

Nguồn sự thật chính xác theo runtime là mã nguồn, OpenAPI khi backend chạy và cấu hình versioned trong `data/`. Khi thay đổi chúng, cập nhật đúng tài liệu chuyên đề trong cùng PR.

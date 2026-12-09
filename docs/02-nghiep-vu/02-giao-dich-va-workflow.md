# Giao dịch, workflow và sổ cái nghiệp vụ

**Trạng thái:** chuẩn v2 được duy trì trong v3

## Giao dịch được mô phỏng

- Chuyển tiền P2P giữa các ví nội bộ.
- Thanh toán merchant theo `authorize → capture` và trạng thái hold phù hợp.
- Bơm lỗi tất định chỉ dành cho demo/test, bật bằng cờ cấu hình; không phải mô hình phân bố lỗi thực tế.
- Idempotency dùng `client_request_id` cho đường ghi giao dịch.

## Workflow có phiên bản

Workflow là ruleset được lưu và vận hành theo version. Ticket nhận `workflow_version_id` lúc tạo, do đó audit/decision trace của ticket cũ không đổi khi ruleset mới được kích hoạt.

Chu trình thay đổi: **draft → validate → simulate/dry-run → submit/sign → approve → activate**, với rollback có kiểm soát. Người soạn không tự phê duyệt/kích hoạt. Validation kiểm schema, tập fact đóng và các hành động được phép; dry-run báo các case đổi kết quả trước khi đưa vào hoạt động.

## Nguyên tắc quyết định

- Engine dùng dữ liệu giao dịch và fact do tool sinh, không dùng số tiền/trạng thái do model tạo.
- Nhánh có hoàn tiền chỉ tạo proposal; thực thi nằm sau phê duyệt.
- `other_problem`/`manual_review` không đi qua phân loại tự động.
- Hành vi phân loại có thể thay đổi theo ruleset, nhưng không được phá các bất biến an toàn ở tài liệu nền tảng.

## Sổ kép và đối soát

Mỗi chuyển động tiền ghi journal/ledger entry cân bằng. Số dư tài khoản phải khớp tổng bút toán. Khi hoàn tiền, service kiểm idempotency, trạng thái proposal, quyền, snapshot và số dư nguồn trước khi ghi. Job đối soát định kỳ chỉ phát cảnh báo khi thấy lệch; không tự sửa lịch sử.

## Dữ liệu nguồn

- Ruleset/version: `data/workflow_versions/`
- Tham số nghiệp vụ: `data/workflow/params.yaml`
- Transaction/demo seed: các service DB và script seed
- Chính sách dẫn chiếu: `data/policies.yaml` và `data/policy_docs/`

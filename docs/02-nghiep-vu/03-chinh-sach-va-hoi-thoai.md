# Chính sách và hội thoại khách hàng

**Trạng thái:** chuẩn v3 hiện hành

## Chính sách

`data/policies.yaml` là registry có cấu trúc (mã điều khoản, điều kiện hiệu lực, citation cho khách và đường dẫn nguồn). Văn bản nguồn là Markdown dưới `data/policy_docs/`; đoạn `excerpt` phải được đọc lại từ file nguồn, không được lấy thay bằng chuỗi `citation_customer`.

Chính sách chỉ là căn cứ diễn giải/quy trình. Khi trả lời, hiển thị mã điều khoản và nguồn để người dùng/nhân viên có thể kiểm tra.

## Vòng đời hội thoại

| Pha | Khách gửi tin nhắn | Ý nghĩa |
|---|---|---|
| `OPEN` | Có | Hỏi đáp chính sách hoặc mô tả/nhận nhãn khiếu nại |
| `LOCKED` | Không | Ticket chờ nhân viên, merchant, đối tác hoặc an ninh |
| `ENDED` | Không, vĩnh viễn | Có kết quả cuối; mở ticket/thread mới nếu cần |

Message là append-only. Mỗi ticket tối đa một conversation; conversation không gắn ticket vẫn có thể tồn tại để hỏi đáp. API/service kiểm owner và kiểm pha trước khi append, nên UI không phải hàng rào duy nhất.

## Thông báo trạng thái

Khi ticket đổi trạng thái, hook ở đường đổi trạng thái sẽ đẩy một message hệ thống vào đúng conversation gắn ticket, theo cặp idempotent `(ticket_id, target_state)`. Form tạo ticket không có conversation thì không đẩy. `EXECUTION_FAILED` giữ thread `LOCKED` để tránh nói sai rằng việc xử lý đã xong.

## Ranh giới phát ngôn

Trợ lý có thể hỏi thêm, đề xuất loại khiếu nại, thông báo trạng thái đã có và dẫn chiếu chính sách. Trợ lý không dự đoán kết quả, hứa hoàn tiền, đưa số liệu không có từ tool, hoặc tiết lộ dữ liệu của người khác. Transcript gốc là bằng chứng; bản tóm tắt AI chỉ là lớp hỗ trợ nhân viên đọc nhanh.

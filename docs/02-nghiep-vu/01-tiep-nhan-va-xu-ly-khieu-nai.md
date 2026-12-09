# Tiếp nhận và xử lý khiếu nại

**Trạng thái:** chuẩn nghiệp vụ hiện hành · **Áp dụng:** v1–v3

## Luồng tiếp nhận

1. Khách đăng nhập, chọn giao dịch và loại khiếu nại trên form; hoặc nhận nhãn đề xuất từ Trợ lý AI rồi chuyển sang form.
2. API kiểm chủ sở hữu giao dịch, kiểm trường bắt buộc và tạo ticket. Không có API riêng để trợ lý tạo ticket.
3. Engine đọc dữ liệu/tool, ghi decision trace, tạo đề xuất hoặc đưa ticket tới trạng thái phù hợp.
4. Nếu có thay đổi tiền, ticket dừng ở phê duyệt của người có thẩm quyền. Chỉ hành động thực thi sau phê duyệt mới ghi sổ.
5. Khách theo dõi trạng thái; kết quả và căn cứ được hiển thị sau khi trạng thái đã có thật.

## Loại tiếp nhận

| Category | Ví dụ | Đường xử lý |
|---|---|---|
| `chuyen_nham` | Chuyển nhầm người nhận | Đối chiếu/chính sách, có thể đề xuất hoặc từ chối |
| `tien_chua_ve` | Chuyển thành công nhưng bên nhận chưa có | Đối soát đối tác, chờ SLA hoặc xử lý tiếp |
| `tru_tien_hai_lan` | Cùng giao dịch bị trừ hai lần | Kiểm lịch sử trùng lặp, đề xuất khi đủ căn cứ |
| `hoan_tien` | Hoàn tiền dịch vụ | Kiểm loại merchant và việc cung cấp dịch vụ |
| `other_problem` | Sự cố ngoài bốn luồng | Bắt buộc mô tả, vào `PENDING_HUMAN_REVIEW` |

## Trạng thái ticket

Các trạng thái chính gồm `NEW`, `PROCESSING`, `PROPOSED`, `PENDING_APPROVAL`, `AWAITING_PARTNER`, `AWAITING_MERCHANT`, `PENDING_HUMAN_REVIEW`, `ESCALATED_FRAUD`, `EXECUTED`, `REJECTED`, `NO_ACTION_NEEDED`, `EXECUTION_FAILED`, `CLOSED`.

- `EXECUTED`, `REJECTED`, `NO_ACTION_NEEDED`, `CLOSED` là kết thúc nghiệp vụ.
- `EXECUTION_FAILED` không được coi là đã giải quyết; phải giữ để chuyên viên can thiệp.
- Mọi đổi trạng thái ghi audit và, nếu có thread gắn ticket, tạo đúng một message hệ thống tương ứng.

## Phê duyệt và quyền

Đề xuất đi qua cấp L1–L4 theo hạn mức. Người duyệt chỉ được hành động trong thẩm quyền và cần session hợp lệ. Cấp L4 xem audit trail; case nghi ngờ gian lận thuộc `security_officer`. Quy tắc duyệt và thực thi kiểm lại ở backend, không tin dữ liệu UI.

## Khiếu nại lại và xử lý thủ công

- Ticket bị từ chối có thể được khiếu nại lại theo giới hạn nghiệp vụ; khiếu nại lại là ticket/thread mới liên kết ticket cũ.
- Hàng chờ thủ công dành cho `other_problem`, các nhánh workflow cần người xem xét và lỗi thực thi. Mọi thao tác manual review ghi activity log.

## Trải nghiệm khách hàng

Người dùng luôn có đường quay lại trang chủ hoặc trang cha. Trạng thái chờ phải ghi rõ đang chờ ai và SLA, không hiển thị raw state/reason kỹ thuật. Giao diện không được nói “đã hoàn tiền” trước khi `EXECUTED`.

# Demo chuyển nhầm giữa hai ví

Khởi động lại backend và frontend sau khi đổi nhánh. Với môi trường dùng Alembic, áp dụng migration `008_return_request` trước khi chạy. SQLite demo tự tạo bảng lúc khởi động. Dùng một cửa sổ thường và một cửa sổ riêng tư để hai phiên đăng nhập độc lập.

1. Đăng nhập ví A bằng số `0901234567`. Mã OTP demo là `482910`.
2. Vào **Ví của tôi → Chuyển tiền**. Chọn ví nội bộ và gửi 2.000.000 đồng đến `0907654321`. Chọn giao dịch vừa tạo để có bút toán gốc đầy đủ.
3. Từ lịch sử ví A, bấm **Khiếu nại giao dịch này → Chuyển nhầm người nhận → Chuyển nhầm người**. Mở trang theo dõi để xem hạn phản hồi. Gửi lại cùng giao dịch sẽ dẫn về hồ sơ cũ.
4. Trong cửa sổ riêng tư, đăng nhập ví B bằng `0907654321`. Vào **Ví của tôi → Yêu cầu hoàn trả**. Kiểm tra mã giao dịch và số tiền. Bấm **Đồng ý hoàn trả**, nhập OTP demo rồi xác nhận. Chỉ ví B có thể trả lời.
5. Làm mới trang theo dõi của A và số dư hai ví. Đối chiếu số dư với trước bước 2. Kết quả là `RETURN_COMPLETED`, không có đề xuất duyệt hoàn tiền.

## Tình huống khác

Tạo giao dịch mới cho từng kịch bản. Thông báo và nhắc nhở hiển thị trong ứng dụng. OTP và đối tác đều được mô phỏng.

| Kịch bản | Kết quả |
| --- | --- |
| B xác nhận từ chối | Hồ sơ kết thúc, số dư giữ nguyên sau giao dịch gốc. |
| B không trả lời | Nhắc sau 24 giờ. Sau 72 giờ chuyển hàng chờ xem xét thủ công. |
| B chuyển riêng lại đúng số tiền trước khi xác nhận | Chuyển chuyên viên kiểm tra, không tự động trả thêm. |
| B không đủ số dư, ví bị khóa hoặc bút toán gốc không khớp | Chuyên viên nhận lý do và có thể đóng hồ sơ kèm ghi chú. |
| A chọn nghi bị lừa đảo hoặc chuyển từ 5 triệu đồng trở lên | Chuyển an ninh. Không gửi yêu cầu tự nguyện. |
| Bật mô phỏng và chọn “Ví liên kết đã nhận tiền · thử chuyển nhầm” | Khi khiếu nại, chuyên viên nhận mã tra soát mô phỏng. Không ghi có tiền khi chưa có kết quả. |

Kịch bản ví liên kết cần `ENABLE_FAULT_INJECTION=true` và `NEXT_PUBLIC_ENABLE_FAULT_INJECTION=true`. Mốc 24 và 72 giờ được kiểm thử bằng cách truyền thời điểm vào `scan_returns` trong `tests/test_api/test_returns.py`. Không cần sửa đồng hồ máy.

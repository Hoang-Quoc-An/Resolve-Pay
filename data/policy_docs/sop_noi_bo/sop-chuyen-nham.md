# QUY TRÌNH NỘI BỘ — KHIẾU NẠI CHUYỂN NHẦM NGƯỜI NHẬN

| | |
|---|---|
| **Số hiệu** | SOP-CN/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Khiếu nại thuộc nhóm *chuyển nhầm người nhận* |
| **Điều khoản** | 1 — `SOP-TRUNGGIAN-KHONGTHUHOI` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định cách xử lý khi khách chuyển tiền **thành công** tới đúng thông tin mình đã nhập, nhưng sau đó xác định người nhận không phải người mình định chuyển.

Đây là loại khiếu nại dễ gây hiểu nhầm nhất giữa khách và ví: giao dịch **không có lỗi kỹ thuật nào**, nên không có gì để "sửa"; điều khách cần lại là thứ ví không có thẩm quyền làm.

## Điều 2. Nguyên tắc nền

Ví điện tử là **trung gian thanh toán**. Ví thực hiện lệnh chuyển tiền theo đúng thông tin người dùng nhập. Khi lệnh đã hoàn tất và tiền đã ghi có cho người nhận, khoản tiền đó thuộc quyền định đoạt của người nhận.

Ví **không có quyền tự động ghi nợ tài khoản người nhận** để thu hồi một giao dịch hợp lệ. Làm vậy là lấy tiền của một khách hàng để trả cho một khách hàng khác dựa trên lời khai một phía.

Tranh chấp giữa người chuyển và người nhận là **quan hệ dân sự giữa hai bên**, không phải sự cố dịch vụ của ví.

## Điều 3. Giao dịch hợp lệ, ví không tự thu hồi

**Mã tra cứu:** `SOP-TRUNGGIAN-KHONGTHUHOI`

**3.1. Điều kiện áp dụng.** Giao dịch ở trạng thái thành công **và** không có dấu hiệu gian lận. Nếu có dấu hiệu gian lận, hồ sơ chuyển sang [quy trình rà soát gian lận](sop-gian-lan.md), không áp điều này.

**3.2. Kết luận.** Không phát sinh hành động tài chính. Không tạo đề xuất hoàn tiền. Ví không liên hệ người nhận thay khách.

**3.3. Trình tự xử lý.**
1. Xác nhận giao dịch thành công và thông tin người nhận khớp thông tin khách đã nhập.
2. Kiểm dấu hiệu gian lận. Có dấu hiệu ⇒ chuyển hồ sơ, dừng quy trình này.
3. Giải thích cho khách theo mục 3.4, kèm hướng dẫn ở mục 3.5.

**3.4. Nội dung thông báo cho khách hàng.**

> Giao dịch đã chuyển thành công đến đúng thông tin quý khách nhập. Ví điện tử không có quyền tự động thu hồi tiền từ tài khoản người nhận.

**3.5. Hướng dẫn cho khách hàng.** Khách liên hệ trực tiếp người nhận để giải quyết. Ví cung cấp mã giao dịch và thời điểm giao dịch để khách làm bằng chứng khi cần.

**3.6. Ghi chú nội bộ.** Giao dịch hợp lệ; hướng dẫn khách liên hệ người nhận.

**3.7. Ví cung cấp thông tin gì về người nhận.** Chỉ ba mục: mã giao dịch, thời điểm giao dịch, số tiền. Thêm **bốn số cuối** của số điện thoại hoặc số tài khoản người nhận để khách đối chiếu.

Không cung cấp: họ tên đầy đủ, số điện thoại đầy đủ, số tài khoản đầy đủ, địa chỉ, hay bất kỳ thông tin định danh nào khác của người nhận. Đó là **dữ liệu cá nhân của bên thứ ba** và người nhận không phải bên yêu cầu tra soát. Chuyên viên không được "linh động" ở mục này kể cả khi khách bức xúc — xem `ND13-PDPA-KHONGTIETLO`.

**3.8. Khi khách có văn bản của cơ quan có thẩm quyền.** Chuyên viên **không tự xử lý**. Chuyển Bộ phận Pháp chế trong ngày làm việc, ghi số hiệu văn bản vào nhật ký. Ví cung cấp thông tin **đúng phạm vi văn bản yêu cầu**, không thêm mục nào. Việc thu hồi tiền, nếu có, do cơ quan có thẩm quyền quyết định — ví thực hiện theo quyết định, không tự quyết.

**3.9. Câu chữ cho tình huống khách phản ứng gay gắt.** Ba câu cố định, dùng đúng thứ tự, không tự diễn đạt lại:

1. *"Chúng tôi rất tiếc về sự việc này và hiểu quý khách đang lo lắng."*
2. *"Chúng tôi đã kiểm tra và giao dịch được thực hiện đúng thông tin quý khách nhập. Ví điện tử không có quyền tự động thu hồi tiền từ tài khoản người nhận."*
3. *"Chúng tôi có thể cung cấp mã giao dịch và thời điểm giao dịch để quý khách sử dụng khi làm việc với người nhận hoặc cơ quan có thẩm quyền."*

**Không hứa hẹn bất cứ điều gì ngoài ba câu trên**, kể cả "để em xem có cách nào không". Câu đó tạo kỳ vọng mà quy trình không đáp ứng được, và lần liên hệ sau khách sẽ viện dẫn nó.

## Điều 4. Căn cứ tham chiếu nội bộ

Nguyên tắc ở Điều 2 được **suy diễn có căn cứ** từ khung pháp lý về trung gian thanh toán cộng với thực tiễn quy trình chăm sóc khách hàng công khai của các ví phổ biến. **Không có điều khoản pháp luật nào phát biểu trực tiếp nguyên tắc này**, nên tài liệu xếp loại quy trình nội bộ, và **trích dẫn cho khách ở mục 3.4 không viện dẫn số hiệu văn bản**.

Ghi chú này lặp lại có chủ ý phần đã nêu ở [`19-policy-registry.md`](../../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) §3.3 — đây là điều khoản duy nhất trong registry có tình trạng căn cứ như vậy.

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

**3.2. Hỗ trợ hoàn trả tự nguyện.** Chỉ gửi yêu cầu khi giao dịch chuyển tiền thành công, đã ghi nợ và không có tín hiệu gian lận. Không tạo đề xuất hoàn tiền cho L1–L4. Nhân viên không thể đồng ý thay người nhận.

**3.3. Trình tự xử lý.**
1. Mỗi giao dịch có tối đa một yêu cầu. Gửi vào ví người nhận hoặc tạo tra soát qua đối tác mô phỏng.
2. Nhắc người nhận sau 24 giờ. Sau 72 giờ chuyển chuyên viên, không tiếp nhận xác nhận muộn.
3. Khi từ chối, thông báo cho người gửi và kết thúc. Khi đồng ý, xác thực OTP, đối chiếu giao dịch gốc, tài khoản và số dư. Chỉ chuyển đúng số tiền về ví gốc một lần.
4. Nếu có giao dịch ngược chiều có thể là hoàn trả, thiếu số dư hoặc không đủ điều kiện, dừng ghi nợ và chuyển chuyên viên đối chiếu. Đóng hồ sơ thủ công không chuyển tiền.

**3.4. Thông báo.** Ví hỗ trợ gửi yêu cầu hoàn trả và theo dõi phản hồi. Việc hoàn trả cần sự đồng ý của người nhận và đủ điều kiện giao dịch.

**3.5. Theo dõi.** Tra cứu tiến độ bằng mã hồ sơ. Khi không thu hồi được, lưu biên nhận để làm việc với bộ phận hỗ trợ.

**3.6. Ghi chú nội bộ.** Không yêu cầu người nhận chuyển riêng tới tài khoản khác.

**3.7. Ví cung cấp thông tin gì về người nhận.** Chỉ ba mục: mã giao dịch, thời điểm giao dịch, số tiền. Thêm **bốn số cuối** của số điện thoại hoặc số tài khoản người nhận để khách đối chiếu.

Không cung cấp: họ tên đầy đủ, số điện thoại đầy đủ, số tài khoản đầy đủ, địa chỉ, hay bất kỳ thông tin định danh nào khác của người nhận. Đó là **dữ liệu cá nhân của bên thứ ba** và người nhận không phải bên yêu cầu tra soát. Chuyên viên không được "linh động" ở mục này kể cả khi khách bức xúc — xem `ND13-PDPA-KHONGTIETLO`.

**3.8. Khi khách có văn bản của cơ quan có thẩm quyền.** Chuyên viên **không tự xử lý**. Chuyển Bộ phận Pháp chế trong ngày làm việc, ghi số hiệu văn bản vào nhật ký. Ví cung cấp thông tin **đúng phạm vi văn bản yêu cầu**, không thêm mục nào. Việc thu hồi tiền, nếu có, do cơ quan có thẩm quyền quyết định — ví thực hiện theo quyết định, không tự quyết.

## Điều 4. Căn cứ tham chiếu nội bộ

Nguyên tắc ở Điều 2 được **suy diễn có căn cứ** từ khung pháp lý về trung gian thanh toán cộng với thực tiễn quy trình chăm sóc khách hàng công khai của các ví phổ biến. **Không có điều khoản pháp luật nào phát biểu trực tiếp nguyên tắc này**, nên tài liệu xếp loại quy trình nội bộ, và **trích dẫn cho khách ở mục 3.4 không viện dẫn số hiệu văn bản**.

Ghi chú này lặp lại có chủ ý phần đã nêu ở [`19-policy-registry.md`](../../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) §3.3 — đây là điều khoản duy nhất trong registry có tình trạng căn cứ như vậy.

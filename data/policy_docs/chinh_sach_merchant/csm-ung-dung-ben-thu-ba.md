# CHÍNH SÁCH XỬ LÝ — GIAO DỊCH ỨNG DỤNG BÊN THỨ BA

| | |
|---|---|
| **Số hiệu** | CSM-UDBTB/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Yêu cầu hoàn tiền cho giao dịch thanh toán trong ứng dụng bên thứ ba |
| **Điều khoản** | 1 — `SOP-REFUND-3RDPARTY` |

> Tài liệu nội bộ của một đề tài học tập. Không phải chính sách của tổ chức có thật, không có hiệu lực pháp lý. Xếp loại `chinh_sach_merchant` vì nội dung phản ánh **thỏa thuận với đơn vị phát hành ứng dụng**, không phải quy trình nội bộ thuần túy của ví.

---

## Điều 1. Mục đích

Quy định trách nhiệm xử lý yêu cầu hoàn tiền khi giao dịch được thực hiện trong ứng dụng do **đơn vị phát hành bên thứ ba** vận hành, và ví chỉ đóng vai trò phương tiện thanh toán.

## Điều 2. Nguyên tắc phân định trách nhiệm

Ví thực hiện việc **chuyển tiền**. Nội dung hàng hóa, dịch vụ, và điều kiện hoàn trả do **đơn vị phát hành ứng dụng** quy định và quyết định.

Do đó ví **không tự quyết định** hoàn hay không hoàn cho nhóm giao dịch này. Ví tiếp nhận yêu cầu, chuyển cho đơn vị phát hành, và thông báo lại kết quả cho khách.

Việc này khác với [trùng lặp phía đơn vị bán hàng](../sop_noi_bo/sop-trung-lap.md) ở chỗ: trùng lặp là **sự cố kỹ thuật của giao dịch**, còn ở đây là **tranh chấp về nội dung được mua**.

## Điều 3. Chuyển đơn vị phát hành xử lý

**Mã tra cứu:** `SOP-REFUND-3RDPARTY`

**3.1. Điều kiện áp dụng.** Yêu cầu hoàn tiền thuộc nhóm dịch vụ, **và** loại đơn vị bán hàng là ứng dụng bên thứ ba.

**3.2. Kết luận.** Chuyển đơn vị phát hành xử lý. Ví không tạo đề xuất hoàn tiền.

**3.3. Trình tự xử lý.**
1. Xác định loại đơn vị bán hàng là ứng dụng bên thứ ba.
2. Chuyển yêu cầu tới đơn vị phát hành, lưu mã yêu cầu vào hồ sơ.
3. Chuyển hồ sơ sang trạng thái chờ đơn vị phát hành phản hồi.
4. Thông báo cho khách theo mục 3.4.

**3.4. Nội dung thông báo cho khách hàng.**

> Yêu cầu hoàn tiền cho ứng dụng bên thứ ba do đơn vị phát hành xử lý. Chúng tôi sẽ cập nhật khi có phản hồi.

**3.5. Ghi chú nội bộ.** Chuyển đơn vị phát hành xử lý.

**3.6. Danh mục đơn vị phát hành và đầu mối tiếp nhận.** Là **dữ liệu cấu hình**, không liệt kê trong tài liệu này. Mỗi đơn vị cần bốn trường: mã đơn vị, đầu mối tiếp nhận yêu cầu, thời hạn phản hồi cam kết, và có thỏa thuận ứng trước hay không.

Đơn vị **chưa có trong danh mục** thì hồ sơ không áp điều này mà chuyển [xem xét thủ công](../sop_noi_bo/sop-xem-xet-thu-cong.md) — không suy đoán đầu mối.

**3.7. Thời hạn phản hồi.** Thời hạn cam kết của từng đơn vị lấy từ danh mục ở mục 3.6. Dù đơn vị cam kết bao lâu, toàn bộ hồ sơ vẫn nằm trong trần **30 ngày làm việc** của tra soát (`TT23-15A-SLA30`) — thỏa thuận với đơn vị phát hành **không nới được** thời hạn ví phải trả lời khách.

| Mốc | Việc | Ai |
|---|---|---|
| Hết hạn cam kết của đơn vị | Nhắc lần 1 bằng văn bản, ghi hồ sơ | Chuyên viên |
| 15 ngày làm việc | Leo lên trưởng bộ phận vận hành | Trưởng bộ phận |
| 30 ngày làm việc | Kết luận theo dữ liệu ví đang có | `staff_l4` |

**3.8. Khi hết hạn không có phản hồi.** Ví **không được để hồ sơ treo**. Hết 30 ngày làm việc mà chưa xác định được lỗi thuộc bên nào, ví có **15 ngày làm việc tiếp theo** để thỏa thuận phương án xử lý với khách — nghĩa vụ pháp lý, cùng căn cứ với `TT23-15A-SLA30`.

**Ứng trước cho khách:** chỉ khi thỏa thuận với đơn vị phát hành có điều khoản ứng trước, và do `staff_l4` quyết, `note` ghi rõ căn cứ. Không có điều khoản ứng trước thì ví trình bày trung thực với khách rằng quyết định thuộc đơn vị phát hành.

**3.9. Khi đơn vị phát hành từ chối mà khách không đồng ý.** Ví chuyển **nguyên văn lý do từ chối** cho khách, không diễn giải lại và không tự bình luận đúng sai. Ví không có thẩm quyền phủ quyết quyết định của đơn vị phát hành về nội dung họ bán.

Khách không đồng ý thì hướng dẫn hai đường: khiếu nại trực tiếp với đơn vị phát hành theo kênh của họ, hoặc dùng [đường khiếu nại lại](../../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) đối với **quyết định của ví** nếu khách cho rằng ví xử lý sai quy trình. Hai đường này khác nhau và phải nói rõ để khách không gửi nhầm chỗ.

## Điều 4. Danh mục đơn vị phát hành

Danh mục và ánh xạ sang nguồn xử lý là **dữ liệu cấu hình**, sửa được qua giao diện quản trị. Không liệt kê cứng trong tài liệu này.

# QUY TRÌNH NỘI BỘ — HOÀN TIỀN DỊCH VỤ

| | |
|---|---|
| **Số hiệu** | SOP-HTDV/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Khiếu nại thuộc nhóm *yêu cầu hoàn tiền dịch vụ* |
| **Điều khoản** | 3 — `SOP-REFUND-DICHVU` · `SOP-REFUND-DADUOCCUNGCAP` · `SOP-REFUND-NAPDT` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định điều kiện hoàn tiền cho các giao dịch thanh toán dịch vụ qua ví, phân theo **loại dịch vụ** và **tình trạng cung cấp dịch vụ**.

## Điều 2. Nguyên tắc nền

**Tình trạng cung cấp dịch vụ là lời khai của khách hàng.** Ví không tự xác minh được dịch vụ đã cung cấp hay chưa. Vì vậy thông tin này phải được đánh dấu rõ trong hồ sơ là **lời khai**, không trình bày như dữ liệu đã xác minh — người duyệt cần biết mình đang dựa vào đâu.

**Dịch vụ ghi có tức thời không thuộc diện hoàn.** Khi giá trị đã được chuyển sang một hệ thống ngoài ví ngay tại thời điểm giao dịch, ví không còn khả năng thu hồi.

Mọi khoản hoàn tiền ở quy trình này đều tạo **đề xuất**, bắt buộc chờ phê duyệt của con người.

## Điều 3. Dịch vụ chưa được cung cấp

**Mã tra cứu:** `SOP-REFUND-DICHVU`

**3.1. Điều kiện áp dụng.** Loại dịch vụ thuộc nhóm **có thể hoàn** (học phí, hóa đơn dịch vụ) **và** khách khai dịch vụ chưa được cung cấp.

**3.2. Kết luận.** Đủ điều kiện xem xét hoàn tiền. Tạo **đề xuất hoàn tiền**, bắt buộc chờ phê duyệt.

**3.3. Trình tự xử lý.**
1. Xác định loại dịch vụ.
2. Ghi nhận lời khai của khách về tình trạng cung cấp dịch vụ, **đánh dấu rõ là lời khai**.
3. Lập đề xuất hoàn tiền với số tiền lấy từ chính giao dịch.
4. Chuyển hàng chờ phê duyệt.

**3.4. Nội dung thông báo cho khách hàng.**

> Dịch vụ chưa được cung cấp nên yêu cầu hoàn tiền đủ điều kiện xem xét và đang chờ bộ phận kiểm soát phê duyệt.

**3.5. Ghi chú nội bộ.** Dịch vụ chưa cung cấp; tạo đề xuất bắt buộc qua phê duyệt của con người.

**3.6. Bằng chứng khách cung cấp.** Tình trạng cung cấp dịch vụ là **lời khai**. Bằng chứng không biến lời khai thành sự thật đã xác minh, nhưng nó đổi mức rủi ro mà người duyệt đang gánh — nên phải hiện trong hồ sơ, có nhãn riêng, không trộn vào phần lời khai.

| Bằng chứng | Ý nghĩa cho người duyệt |
|---|---|
| Văn bản/tin nhắn của đơn vị cung cấp xác nhận chưa cung cấp dịch vụ | Mạnh nhất. Đủ để duyệt ở cấp thẩm quyền thông thường |
| Ảnh chụp trạng thái đơn hàng còn "chưa xử lý" | Trung bình. Có thể dựng lại, cần đối chiếu thời điểm |
| Chỉ lời khai của khách | Yếu. Với khoản vượt ngưỡng ở mục 3.8, **phải** liên hệ đơn vị cung cấp trước |

**3.7. Dịch vụ chỉ được cung cấp một phần.** Bộ quy tắc hiện **không có** khái niệm hoàn một phần: `service_delivered` là boolean, và DSL cấm biểu thức nên không thể tính một số tiền dẫn xuất — validator chặn thẳng.

**Đã chốt:** ca dở dang **không tạo đề xuất tự động**. Agent nhận diện và chuyển hồ sơ sang hàng chờ xem xét thủ công để người quyết định. Đường hiện thực: thêm một `reason_code` riêng vào danh mục tiếp nhận của nhóm *hoàn tiền dịch vụ*, và một nhánh đưa `reason_code` đó tới [quy trình xem xét thủ công](sop-xem-xet-thu-cong.md). Không cần fact mới, không cần tool mới. Xem [đề nghị thay đổi](../../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) §2.

Cho tới khi nhánh đó được kích hoạt: khách khai "chưa cung cấp" cho ca dở dang sẽ ra đề xuất hoàn **toàn phần** — người duyệt phải bắt được ở HITL gate và từ chối kèm `note`. Đây là chỗ bộ quy tắc đang dựa vào con người, ghi ra thay vì giả vờ đã kín.

**3.8. Ngưỡng bắt buộc liên hệ đơn vị cung cấp.** Từ **5.000.000đ** trở lên — trùng trần thẩm quyền `staff_l3`, nên mọi khoản phải lên `staff_l4` đều đã có xác nhận của đơn vị cung cấp trong hồ sơ. Dưới ngưỡng, liên hệ là tùy chọn của chuyên viên.

## Điều 4. Dịch vụ đã được cung cấp

**Mã tra cứu:** `SOP-REFUND-DADUOCCUNGCAP`

**4.1. Điều kiện áp dụng.** Loại dịch vụ thuộc nhóm có thể hoàn **và** khách khai dịch vụ đã được cung cấp.

**4.2. Kết luận.** Không thuộc diện hoàn tiền. Không tạo đề xuất.

**4.3. Trình tự xử lý.**
1. Xác định loại dịch vụ và tình trạng cung cấp.
2. Giải thích cho khách theo mục 4.4.
3. Hướng dẫn khách làm việc với đơn vị cung cấp dịch vụ nếu khách không hài lòng về chất lượng — đây là quan hệ giữa khách và đơn vị cung cấp, không phải sự cố thanh toán.

**4.4. Nội dung thông báo cho khách hàng.**

> Dịch vụ đã được cung cấp nên không thuộc diện hoàn tiền theo chính sách.

**4.5. Ghi chú nội bộ.** Dịch vụ đã hoàn tất; không tạo đề xuất.

**4.6. Ranh giới "đã cung cấp" và "đã cung cấp nhưng không đúng cam kết".** Cả hai đều thuộc điều này, và **đó là chủ ý**: ví thanh toán, ví **không thẩm định chất lượng dịch vụ**. Phán rằng một khóa học dạy không hay hay một bữa ăn không ngon là việc ví không có thẩm quyền lẫn dữ liệu để làm.

Khác nhau ở **câu chữ**, không ở kết luận. Với ca không đúng cam kết, dùng:

> *"Dịch vụ đã được cung cấp nên khoản thanh toán không thuộc diện hoàn tiền theo chính sách. Về chất lượng dịch vụ, quý khách vui lòng làm việc trực tiếp với đơn vị cung cấp; chúng tôi có thể cung cấp mã giao dịch để quý khách sử dụng."*

Đây là nhánh khách phản ứng mạnh nhất trong cả quy trình. Chuyên viên **không được** hứa "để em phản ánh với bên đó" — ví không có nghĩa vụ và thường không có kênh làm việc đó.

Ca dịch vụ **cung cấp dở dang** thì khác hẳn: xem mục 3.7, không áp điều này.

## Điều 5. Dịch vụ ghi có tức thời

**Mã tra cứu:** `SOP-REFUND-NAPDT`

**5.1. Điều kiện áp dụng.** Loại dịch vụ là nạp tiền điện thoại hoặc dịch vụ tương đương có ghi có ngay tại thời điểm giao dịch. Điều kiện này **không xét** tình trạng cung cấp dịch vụ — loại dịch vụ tự nó đã quyết định kết luận.

**5.2. Kết luận.** Không thuộc diện hoàn tiền. Không tạo đề xuất.

**5.3. Trình tự xử lý.**
1. Xác định loại dịch vụ là ghi có tức thời.
2. Giải thích cho khách theo mục 5.4.

**5.4. Nội dung thông báo cho khách hàng.**

> Dịch vụ nạp tiền điện thoại được ghi có ngay phía nhà mạng nên không hỗ trợ hoàn tiền.

**5.5. Ghi chú nội bộ.** Dịch vụ tức thời không thuộc diện hoàn.

**5.6. Khi khách nạp nhầm số điện thoại.** Vẫn **không thuộc diện hoàn**: giá trị đã ghi có cho thuê bao nhận ngay tại thời điểm giao dịch, ví không có khả năng thu hồi từ hệ thống nhà mạng.

Ví hỗ trợ đúng hai việc: cung cấp **mã giao dịch, thời điểm, số tiền, và số thuê bao đã nạp** để khách tự làm việc với nhà mạng; và hướng dẫn khách kênh tiếp nhận của nhà mạng nếu biết.

Ví **không** liên hệ nhà mạng thay khách, và **không** cung cấp thông tin chủ thuê bao nhận — đó là dữ liệu của bên thứ ba.

> *"Giao dịch nạp tiền điện thoại được ghi có ngay cho thuê bao nhận nên chúng tôi không thu hồi lại được. Chúng tôi cung cấp mã giao dịch và số thuê bao đã nạp để quý khách làm việc trực tiếp với nhà mạng."*

Về bản chất đây là cùng loại tình huống với [chuyển nhầm người nhận](sop-chuyen-nham.md): giao dịch hợp lệ, thực hiện đúng thông tin khách nhập, và bên nhận đã có tiền. Chuyên viên có thể mượn ba câu ở mục 3.9 của quy trình đó khi khách phản ứng gay gắt.

## Điều 6. Danh mục loại dịch vụ

Danh mục loại dịch vụ và ánh xạ sang từng điều khoản trên là **dữ liệu cấu hình**, sửa được qua giao diện quản trị. **Không liệt kê cứng trong tài liệu này** — thêm một loại dịch vụ mới không phải là sửa quy trình.

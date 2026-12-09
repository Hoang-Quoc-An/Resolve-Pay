# QUY TRÌNH NỘI BỘ — XỬ LÝ GIAO DỊCH TRÙNG LẶP

| | |
|---|---|
| **Số hiệu** | SOP-TL/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Khiếu nại thuộc nhóm *bị trừ tiền hai lần* |
| **Điều khoản** | 3 — `SOP-DUP-INTERNAL` · `SOP-DUP-MERCHANT` · `SOP-DUP-NONE` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định cách xác định hai giao dịch có **thực sự trùng lặp** hay không, và ai chịu trách nhiệm hoàn khoản thừa khi có trùng lặp.

Khách thấy hai lần trừ tiền thì gọi đó là trùng lặp. Hai giao dịch giống nhau về số tiền và thời điểm **chưa chắc** là trùng lặp — có thể là hai đơn hàng khác nhau. Kết luận sai theo hướng nào cũng tốn: hoàn nhầm thì mất tiền, từ chối nhầm thì khách mất tiền.

## Điều 2. Năm điều kiện xác nhận trùng lặp

Hai giao dịch được xem là trùng lặp khi thỏa **đồng thời cả năm**:

| # | Điều kiện |
|---|---|
| 1 | Khác mã giao dịch |
| 2 | Cùng mã tham chiếu đơn hàng |
| 3 | Cùng số tiền |
| 4 | Cùng đơn vị bán hàng |
| 5 | Cách nhau trong cửa sổ thời gian cho phép |

Thiếu **bất kỳ** điều kiện nào ⇒ không xác nhận trùng lặp, áp Điều 5.

Cửa sổ thời gian là **tham số vận hành**, sửa được qua giao diện quản trị mà không cần phát hành phần mềm. Giá trị hiện hành tra ở bảng tham số, **không ghi cứng trong tài liệu này** — ghi vào đây là tạo bản sao thứ hai của một con số sẽ đổi.

Việc đối chiếu chỉ thực hiện trên giao dịch **của chính khách hàng yêu cầu**. Giao dịch của người khác không bao giờ được đưa vào so khớp.

## Điều 3. Trùng lặp phát sinh phía ví

**Mã tra cứu:** `SOP-DUP-INTERNAL`

**3.1. Điều kiện áp dụng.** Xác nhận trùng lặp theo Điều 2, **và** nguồn xử lý giao dịch là hệ thống nội bộ của ví.

**3.2. Kết luận.** Ví chịu trách nhiệm. Tạo **đề xuất hoàn** phần giao dịch thừa, bắt buộc chờ phê duyệt.

**3.3. Trình tự xử lý.**
1. Đối chiếu đủ năm điều kiện ở Điều 2, ghi lại mã giao dịch bị khớp và khoảng cách thời gian.
2. Tra nguồn xử lý của đơn vị bán hàng. Nguồn là bên thứ ba ⇒ áp Điều 4, không áp điều này.
3. Lập đề xuất hoàn **đúng số tiền của một giao dịch**, không phải tổng hai giao dịch.
4. Chuyển hàng chờ phê duyệt.

Bước 3 là chỗ sai tốn kém nhất của quy trình: hoàn tổng hai giao dịch nghĩa là khách nhận về cả khoản đã mua hợp lệ.

**3.4. Nội dung thông báo cho khách hàng.**

> Chúng tôi xác nhận có 2 giao dịch trùng cùng mã tham chiếu và số tiền. Giao dịch thừa sẽ được hoàn lại sau khi bộ phận kiểm soát phê duyệt.

**3.5. Ghi chú nội bộ.** Trùng lặp kỹ thuật phía ví; đủ điều kiện hoàn giao dịch thừa sau phê duyệt của con người.

**3.6. Trùng lặp từ ba giao dịch trở lên.** Hoàn **(n − 1)** khoản — giữ lại đúng một giao dịch hợp lệ. Thẩm quyền phê duyệt tính trên **tổng số tiền hoàn**, không tính trên một giao dịch: ba giao dịch 2 triệu bị trùng là khoản hoàn 4 triệu, không phải 2 triệu.

> **Giới hạn đã biết.** `check_duplicate_transaction` hiện trả về **một** giao dịch khớp, nên engine chỉ phát hiện được **cặp đầu tiên**. Ca ba giao dịch trở lên: engine lập đề xuất cho một khoản, chuyên viên rà tay phần còn lại và lập đề xuất bổ sung, ghi rõ trong `note` là thuộc cùng chuỗi trùng lặp. Nâng tool lên nhiều kết quả là **thay đổi code** — xem [đề nghị thay đổi](../../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) §5.

## Điều 4. Trùng lặp phát sinh phía đơn vị bán hàng

**Mã tra cứu:** `SOP-DUP-MERCHANT`

**4.1. Điều kiện áp dụng.** Xác nhận trùng lặp theo Điều 2, **và** nguồn xử lý giao dịch là đơn vị bán hàng hoặc bên thứ ba.

**4.2. Kết luận.** Chuyển đơn vị bán hàng đối soát. Ví **không** tạo đề xuất hoàn ở bước này.

**4.3. Trình tự xử lý.**
1. Xác nhận trùng lặp và xác định nguồn xử lý là bên thứ ba.
2. Gửi yêu cầu đối soát tới đơn vị bán hàng, lưu mã yêu cầu vào hồ sơ.
3. Chuyển hồ sơ sang trạng thái chờ đơn vị bán hàng xác nhận.

**4.4. Nội dung thông báo cho khách hàng.**

> Chúng tôi đang đối chiếu với đơn vị bán hàng để xác minh giao dịch trùng.

**4.5. Ghi chú nội bộ.** Chuyển merchant đối soát.

**4.6. Thời hạn chờ đơn vị bán hàng.** Nằm trong trần 30 ngày làm việc của toàn bộ tra soát (`TT23-15A-SLA30`) — thời hạn với merchant **không phải** một đồng hồ riêng chạy thêm.

| Mốc | Việc | Ai |
|---|---|---|
| 07 ngày làm việc | Nhắc lần 1, ghi hồ sơ | Chuyên viên |
| 15 ngày làm việc | Leo lên trưởng bộ phận; đối chiếu bằng dữ liệu đối soát nội bộ thay vì chờ tiếp | Trưởng bộ phận |
| 30 ngày làm việc | Kết luận theo dữ liệu ví đang có, không chờ merchant nữa | `staff_l4` |

**Ứng trước cho khách:** `staff_l4` quyết, và chỉ khi dữ liệu ví **tự nó đã đủ** xác nhận trùng lặp theo năm điều kiện ở Điều 2. Không đủ năm điều kiện thì không ứng trước — chờ merchant hoặc kết luận theo Điều 5.

## Điều 5. Không đủ căn cứ xác nhận trùng lặp

**Mã tra cứu:** `SOP-DUP-NONE`

**5.1. Điều kiện áp dụng.** Không thỏa đủ năm điều kiện ở Điều 2. Đây là nhánh mặc định của nhóm khiếu nại này.

**5.2. Kết luận.** Không phát sinh hành động tài chính. Không tạo đề xuất hoàn tiền.

**5.3. Trình tự xử lý.**
1. Ghi lại **điều kiện nào không thỏa** — thông tin này bắt buộc có trong hồ sơ.
2. Giải thích cho khách theo mục 5.4, nêu rõ điểm khác biệt giữa hai giao dịch.

Bước 1 là thứ phân biệt "đã kiểm và không trùng" với "chưa kiểm". Thiếu nó, hồ sơ không giải thích được vì sao từ chối.

**5.4. Nội dung thông báo cho khách hàng.**

> Hai giao dịch có mã đơn hàng khác nhau nên không thuộc trường hợp bị trừ tiền hai lần.

**5.5. Ghi chú nội bộ.** Không đủ năm điều kiện xác nhận trùng lặp.

**5.6. Câu chữ theo đúng điều kiện không thỏa.** Câu ở mục 5.4 chỉ đúng khi điều kiện không thỏa là **mã tham chiếu**. Dùng nó cho ca lệch số tiền là đưa khách một lời giải thích không khớp trường hợp của họ — khách sẽ phản hồi lại ngay, và lần đó ví mất niềm tin của khách chứ không chỉ mất thêm một lượt xử lý.

| Điều kiện không thỏa | Câu trả lời |
|---|---|
| Mã tham chiếu khác nhau | *"Hai giao dịch có mã đơn hàng khác nhau nên không thuộc trường hợp bị trừ tiền hai lần."* |
| Số tiền khác nhau | *"Hai giao dịch có số tiền khác nhau nên không phải một giao dịch bị lặp. Chúng tôi đã kiểm tra và cả hai đều là giao dịch hợp lệ."* |
| Ngoài cửa sổ thời gian | *"Hai giao dịch cách nhau quá xa để được xem là lặp kỹ thuật. Đây là hai lần thanh toán riêng biệt."* |
| Khác đơn vị bán hàng | *"Hai giao dịch thuộc hai đơn vị bán hàng khác nhau nên không phải giao dịch trùng."* |
| Không tìm thấy giao dịch thứ hai | *"Chúng tôi chỉ ghi nhận một giao dịch cho nội dung này. Quý khách vui lòng kiểm tra lại lịch sử giao dịch."* |

Điều kiện nào không thỏa **phải được ghi vào hồ sơ** theo mục 5.3 — chính dòng đó quyết định dùng câu nào.

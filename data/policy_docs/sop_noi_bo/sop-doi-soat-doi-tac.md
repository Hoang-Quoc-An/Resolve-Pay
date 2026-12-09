# QUY TRÌNH NỘI BỘ — ĐỐI SOÁT VỚI ĐỐI TÁC VÀ HOÀN TRẢ KỸ THUẬT

| | |
|---|---|
| **Số hiệu** | SOP-DSDT/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Khiếu nại *tiền chưa về* có phát sinh trừ tiền, hoặc có đối tác tham gia xử lý |
| **Điều khoản** | 2 — `SOP-ROLLBACK-TREO` · `SOP-PARTNER-FAILED` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định cách xử lý hai tình huống mà khách **đã bị trừ tiền nhưng giao dịch không hoàn tất**: lỗi phát sinh phía ví, và lỗi phát sinh phía đối tác. Cả hai đều dẫn tới hoàn tiền, nhưng khác nhau ở bên chịu trách nhiệm và ở dữ liệu cần thu thập trước khi đề xuất.

## Điều 2. Nguyên tắc nền

**Mọi khoản hoàn tiền đều phải qua phê duyệt của con người.** Quy trình này chỉ tạo **đề xuất**; không điều khoản nào ở đây cho phép chuyển tiền tự động. Số tiền hoàn lấy từ dữ liệu giao dịch, **không do người xử lý tự nhập**.

**Trừ tiền phải xác nhận bằng sổ cái.** Trạng thái giao dịch thất bại không đồng nghĩa với việc tiền đã bị trừ. Xác nhận sai ở bước này dẫn tới hoàn một khoản chưa từng bị trừ.

## Điều 3. Giao dịch lỗi kỹ thuật, tiền đã bị trừ

**Mã tra cứu:** `SOP-ROLLBACK-TREO`

**3.1. Điều kiện áp dụng.** Giao dịch ở trạng thái thất bại **và** số tiền đã bị trừ khỏi ví khách.

**3.2. Kết luận.** Đủ điều kiện hoàn trả. Tạo **đề xuất hoàn tiền**, bắt buộc chờ phê duyệt.

**3.3. Trình tự xử lý.**
1. Xác nhận trạng thái thất bại.
2. **Đối chiếu sổ cái**, xác nhận có bút toán ghi nợ tương ứng. Không có bút toán ⇒ áp [Điều 5 của SOP điều tra giao dịch](sop-dieu-tra-giao-dich.md) (`SOP-INV-NOIMPACT`), không áp điều này.
3. Lập đề xuất hoàn tiền với số tiền lấy từ chính giao dịch.
4. Chuyển hàng chờ phê duyệt theo phân cấp thẩm quyền.

**3.4. Nội dung thông báo cho khách hàng.**

> Giao dịch gặp lỗi kỹ thuật nhưng tiền đã bị trừ. Khoản tiền sẽ được hoàn lại sau khi bộ phận kiểm soát phê duyệt.

**3.5. Ghi chú nội bộ.** Đủ điều kiện rollback sau phê duyệt của con người.

**3.6. Khoản tạm giữ không thuộc điều này.** Khoản tiền chỉ được coi là đã trừ khi **có bút toán ghi nợ trong sổ cái**. Khoản tạm giữ chưa giải phóng không phải bút toán ghi nợ — hồ sơ đó thuộc [Điều 5 của quy trình điều tra giao dịch](sop-dieu-tra-giao-dich.md), không lập đề xuất hoàn.

Nhầm hai thứ này theo hướng lập đề xuất nghĩa là **hoàn một khoản chưa từng bị trừ**, và khoản tạm giữ sau đó vẫn tự giải phóng — khách nhận tiền hai lần.

**3.7. Khi giao dịch đã tự hoàn trả nhưng khách vẫn khiếu nại.** Trước khi lập đề xuất, chuyên viên **bắt buộc** rà sổ cái tìm bút toán hoàn cho giao dịch này. Có bút toán hoàn ⇒ không lập đề xuất; trả lời khách kèm **ngày ghi có** và số tiền đã hoàn.

Câu chữ:

> *"Khoản tiền của giao dịch này đã được hoàn về ví của quý khách. Quý khách vui lòng kiểm tra lại lịch sử giao dịch tại thời điểm chúng tôi nêu."*

> **Giới hạn đã biết.** Engine hiện **không có fact** phân biệt "đã hoàn rồi" với "chưa hoàn" — bộ quy tắc chỉ đọc trạng thái giao dịch và `money_deducted`. Bước rà này là **thao tác tay của chuyên viên**, không phải nhánh tự động. Bịt bằng cách thêm fact do tool sinh, tức là code mới; xem [đề nghị thay đổi](../../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) §5.

## Điều 4. Đối tác xác nhận giao dịch thất bại

**Mã tra cứu:** `SOP-PARTNER-FAILED`

**4.1. Điều kiện áp dụng.** Ngân hàng hoặc đối tác xử lý xác nhận giao dịch **không hoàn tất phía họ**.

**4.2. Kết luận.** Đủ điều kiện hoàn trả. Tạo **đề xuất hoàn tiền**, bắt buộc chờ phê duyệt.

**4.3. Trình tự xử lý.**
1. Gửi yêu cầu đối soát tới đối tác, lưu mã tham chiếu đối soát vào hồ sơ.
2. Nhận xác nhận thất bại từ đối tác.
3. Lập đề xuất hoàn tiền, đính kèm mã tham chiếu đối soát làm bằng chứng.
4. Chuyển hàng chờ phê duyệt.

Mã tham chiếu đối soát là **bằng chứng bắt buộc** của hồ sơ này. Không có nó, người duyệt không phân biệt được "đối tác đã xác nhận thất bại" với "ví tự kết luận".

**4.4. Nội dung thông báo cho khách hàng.**

> Ngân hàng đối tác xác nhận giao dịch không hoàn tất. Khoản tiền sẽ được hoàn lại sau khi bộ phận kiểm soát phê duyệt.

**4.5. Ghi chú nội bộ.** Đối tác xác nhận thất bại; đề xuất hoàn tiền.

**4.6. Khi đối tác không phản hồi trong hạn.** Thời hạn tra soát tối đa là **30 ngày làm việc** (`TT23-15A-SLA30`). Ba mốc trong khoảng đó:

| Mốc | Việc | Ai |
|---|---|---|
| 20 ngày làm việc | Nhắc đối tác lần 1 bằng văn bản, ghi vào hồ sơ | Chuyên viên |
| 25 ngày làm việc | Leo lên trưởng bộ phận vận hành; chuẩn bị phương án cho khách | Trưởng bộ phận |
| 30 ngày làm việc (hết hạn) | **Không được để hồ sơ treo tiếp** | `staff_l4` |

Hết 30 ngày làm việc mà **vẫn chưa xác định được lỗi thuộc bên nào**, ví có **15 ngày làm việc tiếp theo** để thỏa thuận phương án xử lý với khách; không thỏa thuận được thì việc giải quyết tranh chấp theo quy định của pháp luật. Mốc 15 ngày này là nghĩa vụ pháp lý, không phải quy ước nội bộ — căn cứ ở cùng điều khoản với `TT23-15A-SLA30`.

**Thẩm quyền quyết định ứng trước cho khách: `staff_l4`.** Đây là khoản chi khi chưa có kết luận lỗi, nên không cấp nào dưới quyết được, và `note` bắt buộc ghi rõ căn cứ ứng trước.

## Điều 5. Trường hợp đối tác còn đang xử lý

Khi đối tác báo giao dịch **đang xử lý, chưa quá hạn**, hồ sơ **không** áp Điều 3 hay Điều 4. Nó chuyển sang trạng thái chờ đối soát và áp thời hạn tra soát theo quy định của pháp luật — điều khoản `TT23-15A-SLA30`, có căn cứ ở văn bản quy phạm chứ không ở quy trình nội bộ này.

Trong thời gian chờ, đoạn hội thoại của khách bị khóa và hiển thị rõ **đang chờ ai** cùng thời hạn tối đa ([`27-kenh-hoi-thoai.md`](../../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) §2).

## Điều 6. Căn cứ tham chiếu nội bộ

Điều 3 và Điều 4 là quy trình nội bộ. Thời hạn tra soát và thời hạn bồi hoàn nằm ở văn bản quy phạm, tra theo `clause_code` riêng — **không nhắc lại trong tài liệu này** để tránh hai bản của cùng một con số.

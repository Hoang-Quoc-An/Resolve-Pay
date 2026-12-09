# QUY TRÌNH NỘI BỘ — RÀ SOÁT DẤU HIỆU GIAN LẬN

| | |
|---|---|
| **Số hiệu** | SOP-GL/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Khiếu nại phát sinh dấu hiệu gian lận. **Bộ quy tắc hiện hành chỉ định tuyến tới quy trình này từ nhóm *chuyển nhầm*** — xem Điều 6 |
| **Điều khoản** | 2 — `SOP-FRAUD-REVIEW` · `SOP-FRAUD-CONFIRMED` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định cách xử lý khi hồ sơ khiếu nại có dấu hiệu gian lận. Về nguyên tắc, quy trình này **cắt ngang** các nhóm khiếu nại khác: khi dấu hiệu gian lận xuất hiện, nó được ưu tiên trước kết luận nghiệp vụ thông thường.

Nguyên tắc đó **chưa được hiện thực hóa đầy đủ** trong bộ quy tắc đang chạy — xem Điều 6.

## Điều 2. Nguyên tắc nền

**Nghi ngờ không phải kết luận.** Hai điều khoản dưới đây khác nhau ở mức độ chắc chắn, và cách xử lý khác nhau tương ứng.

**Không tiết lộ nội dung rà soát cho khách hàng.** Thông báo cho khách ở cả hai trường hợp đều dừng ở mức "hồ sơ đang được thẩm định" — nêu chi tiết dấu hiệu là chỉ cho đối tượng gian lận biết cách né lần sau.

**Hồ sơ gian lận có phạm vi truy cập hẹp.** Chỉ bộ phận an ninh xem được. Hạn chế này áp cho cả hồ sơ, đoạn hội thoại của khách, và mọi bản tóm tắt sinh ra từ đó.

## Điều 3. Có dấu hiệu nghi vấn, chưa xác nhận

**Mã tra cứu:** `SOP-FRAUD-REVIEW`

**3.1. Điều kiện áp dụng.** Hệ thống ghi nhận dấu hiệu gian lận ở mức **nghi vấn**.

**3.2. Kết luận.** Chuyển bộ phận an ninh thẩm định. Không kết luận nghiệp vụ, không tạo đề xuất hoàn tiền, không từ chối khách.

**3.3. Trình tự xử lý.**
1. Ghi nhận dấu hiệu vào hồ sơ.
2. Chuyển hồ sơ sang bộ phận an ninh, **dừng** mọi xử lý nghiệp vụ tự động.
3. Thông báo cho khách theo mục 3.4, không nêu chi tiết dấu hiệu.

**3.4. Nội dung thông báo cho khách hàng.**

> Hồ sơ đang được thẩm định chuyên sâu.

**3.5. Ghi chú nội bộ.** Chuyển đội an ninh rà soát dấu hiệu gian lận.

**3.6. Thời hạn thẩm định và mốc leo thang.** Thẩm định gian lận nằm **trong** trần 30 ngày làm việc của toàn bộ tra soát (`TT23-15A-SLA30`), không phải một đồng hồ riêng.

| Mốc | Việc | Ai |
|---|---|---|
| 05 ngày làm việc | Cập nhật tiến độ cho khách, kể cả khi chưa có kết luận | Bộ phận an ninh |
| 15 ngày làm việc | Leo lên trưởng Bộ phận An ninh; xác định còn thiếu dữ liệu gì | Trưởng bộ phận |
| 30 ngày làm việc | Kết luận theo dữ liệu đang có; hết hạn mà chưa xác định được lỗi thuộc bên nào thì áp mốc 15 ngày làm việc thỏa thuận phương án với khách | `security_officer` + `staff_l4` |

Mốc 05 ngày không phải hình thức. Đoạn hội thoại của khách **bị khóa suốt thời gian này**, và quy định pháp luật yêu cầu ví có giải pháp để khách tra cứu được **tiến độ** xử lý tra soát, không chỉ kết quả cuối. Thread khóa vẫn phải hiển thị tiến độ — xem [`27-kenh-hoi-thoai.md`](../../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) §6.

**3.7. Khi thẩm định kết luận KHÔNG có gian lận.** Hồ sơ quay lại nhóm khiếu nại nghiệp vụ ban đầu và xử lý theo quy trình tương ứng, giữ nguyên thời hiệu đã tính từ ngày khách gửi yêu cầu đầu tiên — khách **không** bị thiệt thời gian vì bước thẩm định.

> **Giới hạn đã biết — cần thay đổi code.** Trong ma trận trạng thái hiện hành, `ESCALATED_FRAUD` **chỉ đi được sang `CLOSED`**. Không có cạnh nào đưa hồ sơ về `INVESTIGATING`. Đây là topology đồ thị (lớp L1), **không sửa được qua giao diện quản trị**.
>
> Cho tới khi có cạnh đó: `security_officer` đóng hồ sơ với `note` ghi rõ "không có yếu tố gian lận", và khách được hướng dẫn gửi yêu cầu mới — thời hiệu 60 ngày vẫn còn nên khách không mất quyền. Đây là đường đi vòng, ghi ra để không ai tưởng là thiết kế. Xem [đề nghị thay đổi](../../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) §4.

## Điều 4. Gian lận đã được xác nhận

**Mã tra cứu:** `SOP-FRAUD-CONFIRMED`

**4.1. Điều kiện áp dụng.** Dấu hiệu gian lận đã được **xác nhận**.

**4.2. Kết luận.** Chuyển Bộ phận An ninh và Pháp chế. Không xử lý theo luồng khiếu nại thông thường.

**4.3. Trình tự xử lý.**
1. Ghi nhận xác nhận vào hồ sơ.
2. Chuyển Bộ phận An ninh và Pháp chế.
3. Thông báo cho khách theo mục 4.4.

**4.4. Nội dung thông báo cho khách hàng.**

> Hồ sơ đã được chuyển tới Bộ phận An ninh và Pháp chế.

**4.5. Ghi chú nội bộ.** Gian lận đã xác nhận; chuyển an ninh/pháp chế.

**4.6. Biện pháp với tài khoản liên quan.** Khi khách **tự đề nghị** tạm dừng dịch vụ do nghi ngờ gian lận hoặc tổn thất, ví phải thực hiện **ngay**, và chịu trách nhiệm với toàn bộ tổn thất tài chính của khách phát sinh **sau** thời điểm đề nghị đó. Đây là nghĩa vụ pháp lý, không phải quyết định nghiệp vụ — không cấp nào được trì hoãn để "xem xét thêm".

Tạm dừng dịch vụ với tài khoản **bị nghi là bên gây ra gian lận** thì khác: quyết định thuộc `security_officer`, `note` bắt buộc nêu căn cứ, và phải thông báo cho chủ tài khoản về việc bị tạm dừng.

**4.7. Thông báo cho bên bị hại.** Khi người khiếu nại chính là đối tượng gian lận và có bên bị hại xác định được, ví **không tự thông báo** cho bên bị hại về nội dung hồ sơ — làm vậy là tiết lộ dữ liệu của một khách hàng cho khách hàng khác. Ví thực hiện tố giác, báo tin cho cơ quan nhà nước có thẩm quyền theo pháp luật về tố tụng hình sự và báo cáo bằng văn bản cho Ngân hàng Nhà nước; việc thông báo cho bên bị hại do cơ quan có thẩm quyền quyết định.

Đồng thời **thông báo bằng văn bản cho khách về tình trạng xử lý** đề nghị tra soát, khiếu nại của họ.

**4.8. Lưu trữ hồ sơ và cung cấp cho cơ quan có thẩm quyền.** Hồ sơ gian lận lưu theo thời hạn của pháp luật về phòng, chống rửa tiền và giao dịch điện tử. Cung cấp cho cơ quan có thẩm quyền **đúng phạm vi văn bản yêu cầu**, qua Bộ phận Pháp chế, ghi số hiệu văn bản vào nhật ký. Không cung cấp qua kênh không chính thức kể cả khi người yêu cầu xưng danh cơ quan.

Khi cơ quan có thẩm quyền thông báo kết quả **không có yếu tố tội phạm**, ví có **15 ngày làm việc** kể từ ngày có kết luận để thỏa thuận với khách về phương án xử lý.

## Điều 5. Quan hệ với các quy trình khác

Khi giao dịch **thành công** và có dấu hiệu gian lận, quy trình này được ưu tiên trước [quy trình chuyển nhầm](sop-chuyen-nham.md) — hồ sơ không được kết luận "giao dịch hợp lệ, ví không thu hồi" khi dấu hiệu gian lận chưa được làm rõ.

## Điều 6. Giới hạn đã biết của bộ quy tắc hiện hành

Bộ quy tắc đang chạy chỉ có nhánh định tuyến tới hai điều khoản của quy trình này **từ nhóm khiếu nại *chuyển nhầm***, và chỉ khi giao dịch ở trạng thái thành công.

Ba nhóm còn lại — *tiền chưa về*, *bị trừ tiền hai lần*, *yêu cầu hoàn tiền dịch vụ* — **không có nhánh gian lận nào**. Một hồ sơ trừ tiền hai lần có dấu hiệu gian lận hiện đi thẳng tới kết luận hoàn tiền, không qua rà soát.

**Đã chốt hướng bịt:** thêm vào mỗi nhóm còn lại hai nhánh đọc `fraud_flag`, đặt **ưu tiên cao hơn mọi nhánh nghiệp vụ** của nhóm đó, để dấu hiệu gian lận luôn được xét trước kết luận nghiệp vụ. Sáu nhánh, dùng lại đúng hai `clause_code` của quy trình này, không cần fact mới và không cần tool mới.

Đây là khoảng trống của **bộ quy tắc**, không phải của tài liệu này. Sửa được qua giao diện quản trị nhưng **phải đi qua trình tự duyệt thay đổi quy trình** — nội dung đề nghị đầy đủ ở [`29-de-nghi-thay-doi-bo-quy-tac.md`](../../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) §1.

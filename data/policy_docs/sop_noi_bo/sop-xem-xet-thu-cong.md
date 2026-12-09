# QUY TRÌNH NỘI BỘ — XEM XÉT THỦ CÔNG

| | |
|---|---|
| **Số hiệu** | SOP-XXTC/2026 |
| **Phiên bản** | 1.0 |
| **Ngày ban hành** | 01/01/2026 |
| **Hiệu lực từ** | 01/01/2026 |
| **Bộ phận ban hành** | Khối Vận hành — Dịch vụ Ví điện tử (đề tài FIN-05, nhóm T240) |
| **Phạm vi áp dụng** | Hồ sơ không xếp được vào nhánh xử lý nào của bộ quy tắc tự động |
| **Điều khoản** | 1 — `SOP-HUMAN-REVIEW` |

> Tài liệu nội bộ của một đề tài học tập. Không phải quy trình của tổ chức có thật, không có hiệu lực pháp lý.

---

## Điều 1. Mục đích

Quy định lối ra cho hồ sơ mà bộ quy tắc tự động **không kết luận được**. Sự tồn tại của điều khoản này là có chủ ý: không có nó, hồ sơ rơi ra ngoài mọi nhánh và treo vô thời hạn.

## Điều 2. Nguyên tắc nền

**Không đoán.** Khi dữ liệu không đủ để xếp hồ sơ vào một nhánh, kết quả đúng là chuyển cho người xem, không phải chọn nhánh gần nhất.

**Không phát sinh tác động tài chính ở bước này.** Chuyển sang xem xét thủ công là chuyển quyền quyết định, không phải ra quyết định.

## Điều 3. Chuyển xem xét thủ công

**Mã tra cứu:** `SOP-HUMAN-REVIEW`

**3.1. Điều kiện áp dụng.** Hồ sơ không thỏa điều kiện của bất kỳ nhánh nào trong nhóm khiếu nại tương ứng, hoặc khách chọn lý do *"Khác"*.

**3.2. Kết luận.** Chuyển hàng chờ xem xét thủ công. Chưa có kết luận nghiệp vụ.

**3.3. Trình tự xử lý.**
1. Ghi nhận hồ sơ vào hàng chờ xem xét.
2. Chuyên viên đọc hồ sơ, gồm **toàn bộ** nội dung khách cung cấp.
3. Chuyên viên chọn một lối ra: phân loại lại, kết luận không hoàn tiền kèm căn cứ, chuyển an ninh, hoặc đóng hồ sơ.
4. Mọi lối ra đều **bắt buộc ghi căn cứ** vào nhật ký.

**3.4. Nội dung thông báo cho khách hàng.**

> Yêu cầu của quý khách đang chờ chuyên viên xem xét.

**3.5. Ghi chú nội bộ.** Không áp ma trận tự động; chuyển hàng chờ xem xét thủ công.

**3.6. Yêu cầu về căn cứ ghi trong nhật ký.** Căn cứ phải dẫn về **nội dung cụ thể trong hồ sơ**, không dẫn về bản tóm tắt tự động. Bản tóm tắt là tiện ích đọc, không phải bằng chứng.

**3.7. Thời hạn và mốc leo thang.** Hàng chờ xem xét thủ công nằm **trong** trần 30 ngày làm việc của toàn bộ tra soát, và trên thực tế phải nhanh hơn nhiều vì đây là bước phân loại chứ không phải bước điều tra.

| Mốc | Việc | Ai |
|---|---|---|
| 01 ngày làm việc | Chuyên viên nhận và chọn lối ra | Chuyên viên |
| 03 ngày làm việc | Chưa chọn được lối ra ⇒ leo lên trưởng bộ phận | Trưởng bộ phận |
| 05 ngày làm việc | Bắt buộc có lối ra. Không có nghĩa là hồ sơ thiếu tiêu chí, không phải thiếu người | `staff_l4` |

**3.8. Khi chuyên viên cần thêm thông tin từ khách.** Đoạn hội thoại của khách **đang bị khóa** và hiện **không có đường hỏi lại** — đây là giới hạn đã biết, đã cân nhắc và chấp nhận ở [ADR-008](../../../docs/01-nen-tang/02-kien-truc-va-quyet-dinh.md), không phải thiếu sót.

Chuyên viên xử lý bằng dữ liệu đang có. Không đủ để phân loại lại ⇒ chọn kết luận không hoàn tiền kèm `note` nêu rõ **thiếu thông tin gì**, và câu trả lời cho khách phải nói rõ khách cần bổ sung gì khi gửi yêu cầu mới. Thời hiệu 60 ngày vẫn còn nên khách không mất quyền.

Tuyệt đối không đoán để lấp chỗ thiếu. Một hồ sơ bị đóng vì thiếu thông tin, kèm hướng dẫn bổ sung, tốt hơn một hồ sơ được phân loại bừa rồi ra quyết định tiền.

**3.9. Phân loại lại hay đóng hồ sơ.**

| Chọn | Khi nào |
|---|---|
| **Phân loại lại** | Đọc hồ sơ xác định được nhóm khiếu nại đúng, **và** dữ liệu hiện có đủ để nhóm đó chạy tới kết luận |
| **Kết luận không hoàn tiền** | Xác định được nhóm nhưng dữ liệu không đủ, hoặc sự việc không thuộc phạm vi ví xử lý |
| **Chuyển an ninh** | Có bất kỳ dấu hiệu gian lận nào — ưu tiên trước cả hai lối trên |
| **Đóng hồ sơ** | Khách rút yêu cầu, hoặc hồ sơ trùng với một yêu cầu đang xử lý |

Dòng "chuyển an ninh" đứng trên cùng về thứ tự xét, dù nằm giữa bảng.

## Điều 4. Chỉ số theo dõi

Tỉ lệ hồ sơ rơi vào điều khoản này là **chỉ số chất lượng của khâu tiếp nhận**, không phải chỉ số công việc của chuyên viên. Tỉ lệ tăng nghĩa là khâu tiếp nhận đang thu thiếu thông tin, hoặc bộ quy tắc thiếu một nhánh.

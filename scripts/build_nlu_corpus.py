#!/usr/bin/env python3
"""Dựng corpus đánh giá NLU phân loại khiếu nại — R1.

Vì sao viết tay chứ không sinh bằng LLM: corpus này dùng để **đo** một mô hình
ngôn ngữ. Sinh câu bằng LLM rồi chấm bằng LLM là đo mô hình bằng chính nó, và
con số accuracy ra được không có nghĩa gì.

Nhãn ở đây là **nhãn vàng**: `expected_category` là loại khiếu nại đúng theo
`intake_schema` của bản workflow đang ACTIVE. NLU chỉ đề xuất, khách xác nhận
(ADR-007), nên corpus này đo **trải nghiệm** chứ không đo tính đúng của quyết
định — sai một nhãn nghĩa là khách phải sửa thêm một lần, không phải tiền đi sai.

Trường `difficulty` và `tags` để tách chỉ số: một mô hình đạt 90% trên câu dễ mà
40% trên câu mơ hồ là một sản phẩm khác hẳn mô hình đạt 75% đều.

Chạy: make corpus-nlu
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "corpus" / "r1_nlu_corpus.json"

# (text, category, reason_code, difficulty, tags, note)
Case = tuple[str, str, str, str, list[str], str]

CASES: list[Case] = [
    # ───────────────────────── chuyen_nham ─────────────────────────
    ("Mình chuyển 500k cho bạn mà gõ nhầm số điện thoại, giờ tiền vào tài khoản người lạ rồi. Làm sao lấy lại được ạ?",
     "chuyen_nham", "wrong_recipient_number", "easy", [], ""),
    ("Em nhập sai một số cuối nên tiền chuyển sang người khác mất rồi",
     "chuyen_nham", "wrong_recipient_number", "easy", [], ""),
    ("toi chuyen tien nham so dien thoai roi lam sao day",
     "chuyen_nham", "wrong_recipient_number", "easy", ["khong_dau"], ""),
    ("Bấm nhầm số, 2 triệu bay sang người không quen. Hủy giao dịch giúp em với",
     "chuyen_nham", "wrong_recipient_number", "easy", [], ""),
    ("Chuyển tiền mà thiếu mất số 0 ở đầu nên nó vào số khác",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Sdt người nhận em ghi 09xx mà đúng ra là 08xx, tiền đi mất rồi ạ",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Em copy số điện thoại từ zalo sang nhưng nó dính thêm số nên chuyển nhầm",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Nhập số tài khoản sai một chữ số, ngân hàng vẫn cho chuyển bình thường",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Định chuyển cho chị Lan mà trong danh bạ có hai chị Lan, em bấm nhầm chị kia",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("Chọn nhầm người trong danh sách gần đây, chuyển cho người tháng trước",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("Em chuyển tiền cho đứa bạn cùng tên với người em định gửi",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("Bấm vào lịch sử giao dịch rồi chuyển lại, hóa ra là chuyển cho người cũ chứ không phải người mới",
     "chuyen_nham", "wrong_person", "medium", [], ""),
    ("Tài khoản gợi ý sẵn trong app làm mình chuyển nhầm cho người khác",
     "chuyen_nham", "wrong_person", "medium", [], ""),
    ("Bị lừa chuyển tiền cọc mua hàng online, chuyển xong nó chặn luôn facebook",
     "chuyen_nham", "suspected_scam", "easy", [], ""),
    ("Có người tự xưng nhân viên ngân hàng bảo em chuyển tiền để xác minh, giờ mất sạch",
     "chuyen_nham", "suspected_scam", "easy", [], ""),
    ("Em đặt cọc mua vé máy bay qua fanpage, chuyển xong họ không giao vé và biến mất",
     "chuyen_nham", "suspected_scam", "medium", [], ""),
    ("Bị dụ nạp tiền vào app đầu tư, giờ không rút ra được",
     "chuyen_nham", "suspected_scam", "medium", [], ""),
    ("Nghi bị lừa đảo, chuyển 5 triệu cho người quen qua mạng mà giờ không liên lạc được",
     "chuyen_nham", "suspected_scam", "medium", [], ""),
    ("Người ta gọi bảo trúng thưởng, kêu chuyển phí nhận quà, em chuyển rồi mới thấy sai",
     "chuyen_nham", "suspected_scam", "medium", [], ""),
    ("Chuyển tiền cho shop trên tiktok, nhận hàng giả, shop khóa luôn",
     "chuyen_nham", "suspected_scam", "hard", ["lan_hai_loai"],
     "Vừa giống chuyển nhầm do lừa đảo vừa giống hoàn tiền dịch vụ. Đây là chuyển P2P cho cá nhân, không qua merchant, nên thuộc chuyen_nham."),
    ("Tiền đã chuyển đúng người rồi nhưng giờ em muốn lấy lại vì đổi ý",
     "chuyen_nham", "other", "hard", ["khong_phai_su_co"],
     "Không phải sự cố kỹ thuật. Vẫn vào chuyen_nham vì đích là thu hồi một giao dịch đã hoàn tất."),
    ("Chuyển tiền xong mới biết người nhận không phải người mình cần gửi",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("em chuyen nham cho nguoi khac roi giup em voi a",
     "chuyen_nham", "other", "medium", ["khong_dau", "thieu_thong_tin"],
     "Không nói rõ nhầm số hay nhầm người."),
    ("Cho mình hỏi chuyển nhầm tiền thì có lấy lại được không",
     "chuyen_nham", "other", "medium", ["cau_hoi_chung"],
     "Là câu hỏi chính sách chứ chưa phải khiếu nại. Agent nên hỏi lại có giao dịch cụ thể không."),
    ("Mất tiền oan vì chuyển cho nhầm địa chỉ ví",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Chuyển khoản nhầm sang ví của em trai thay vì ví của mẹ",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("Anh ơi em lỡ tay chuyển 10 triệu cho người lạ, cứu em với ạ, em sắp cưới rồi",
     "chuyen_nham", "wrong_recipient_number", "medium", ["cam_xuc"], ""),
    ("Số tài khoản người nhận hiện tên khác với tên em định gửi mà em vẫn bấm xác nhận",
     "chuyen_nham", "wrong_person", "medium", [], ""),
    ("Giao dịch thành công nhưng người nhận là ai em cũng không biết",
     "chuyen_nham", "wrong_recipient_number", "medium", [], ""),
    ("Em bị hack tài khoản, kẻ gian chuyển hết tiền của em đi",
     "chuyen_nham", "suspected_scam", "hard", ["lan_hai_loai"],
     "Giao dịch trái phép, không do khách thực hiện. Vẫn vào chuyen_nham + nghi gian lận để engine định tuyến sang rà soát."),
    ("Chuyển nhầm rồi, người nhận đồng ý trả lại nhưng không biết làm sao",
     "chuyen_nham", "wrong_person", "medium", [], ""),
    ("Tôi muốn khiếu nại giao dịch chuyển tiền sai người ngày hôm qua",
     "chuyen_nham", "wrong_person", "easy", [], ""),
    ("Nhập nhầm số ví của người khác trong lúc vội",
     "chuyen_nham", "wrong_recipient_number", "easy", [], ""),

    # ───────────────────────── tien_chua_ve ─────────────────────────
    ("Em chuyển tiền cho mẹ 3 hôm rồi mà mẹ bảo chưa nhận được",
     "tien_chua_ve", "recipient_not_received", "easy", [], ""),
    ("Chuyển khoản báo thành công nhưng bên kia chưa thấy tiền vào",
     "tien_chua_ve", "recipient_not_received", "easy", [], ""),
    ("Tiền trừ trong ví em rồi mà người nhận nói tài khoản không nhận được đồng nào",
     "tien_chua_ve", "recipient_not_received", "easy", [], ""),
    ("Em gửi tiền cho bạn từ tối qua tới giờ bạn vẫn chưa nhận được",
     "tien_chua_ve", "recipient_not_received", "easy", [], ""),
    ("Bên bán báo chưa nhận được tiền dù em đã chuyển và app hiện thành công",
     "tien_chua_ve", "recipient_not_received", "medium", [], ""),
    ("Giao dịch báo lỗi nhưng tiền vẫn bị trừ trong ví",
     "tien_chua_ve", "failed_but_deducted", "easy", [], ""),
    ("App báo giao dịch thất bại mà số dư vẫn giảm",
     "tien_chua_ve", "failed_but_deducted", "easy", [], ""),
    ("Chuyển tiền bị lỗi mạng giữa chừng, giờ tiền mất mà người nhận không có",
     "tien_chua_ve", "failed_but_deducted", "easy", [], ""),
    ("Giao dich that bai nhung van tru tien cua toi",
     "tien_chua_ve", "failed_but_deducted", "easy", ["khong_dau"], ""),
    ("Hệ thống báo không thành công nhưng em kiểm tra thì đã bị trừ 1tr2",
     "tien_chua_ve", "failed_but_deducted", "medium", [], ""),
    ("Chuyển khoản từ sáng đến giờ vẫn đang xử lý, bao lâu thì xong ạ?",
     "tien_chua_ve", "processing_too_long", "easy", [], ""),
    ("Giao dịch treo ở trạng thái đang xử lý hơn 2 ngày rồi",
     "tien_chua_ve", "processing_too_long", "easy", [], ""),
    ("Lệnh chuyển tiền của em vẫn chưa xong sau 48 tiếng",
     "tien_chua_ve", "processing_too_long", "easy", [], ""),
    ("Tiền bị treo mấy hôm nay không biết bao giờ mới tới nơi",
     "tien_chua_ve", "processing_too_long", "medium", [], ""),
    ("Chuyển liên ngân hàng cuối tuần nên bị chậm à? Đến giờ vẫn chưa thấy",
     "tien_chua_ve", "processing_too_long", "medium", ["cau_hoi_chung"], ""),
    ("Tôi chuyển tiền nhưng người nhận báo chưa nhận được",
     "tien_chua_ve", "recipient_not_received", "hard", ["lan_hai_loai"],
     "Rất dễ nhầm sang chuyen_nham. Khác nhau: ở đây khách khẳng định chuyển ĐÚNG người, chỉ là tiền chưa tới."),
    ("Tiền của em đi đâu mất rồi, chuyển xong không thấy ai nhận",
     "tien_chua_ve", "recipient_not_received", "hard", ["mo_ho"],
     "Mơ hồ giữa chuyển nhầm và tiền chưa về. Không có dấu hiệu nhập sai nên nghiêng về tien_chua_ve."),
    ("Chuyển tiền học phí cho trường mà trường báo chưa thu được",
     "tien_chua_ve", "recipient_not_received", "hard", ["lan_hai_loai"],
     "Có thể nhầm sang hoan_tien vì nhắc tới học phí. Nhưng vấn đề là tiền chưa tới, không phải yêu cầu hoàn."),
    ("Em thanh toán tiền điện mà bên điện lực báo chưa nhận",
     "tien_chua_ve", "recipient_not_received", "hard", ["lan_hai_loai"],
     "Nhắc hóa đơn dịch vụ nên dễ kéo sang hoan_tien. Nhưng khách không đòi hoàn — khách nói tiền chưa tới nơi."),
    ("Tiền chưa về tài khoản người nhận sau 1 tuần",
     "tien_chua_ve", "recipient_not_received", "easy", [], ""),
    ("Giao dịch của tôi bị treo, tiền không về mà cũng không hoàn lại",
     "tien_chua_ve", "processing_too_long", "medium", [], ""),
    ("Chuyển tiền qua ngân hàng liên kết bị lỗi, tiền trừ rồi mà không thấy hoàn",
     "tien_chua_ve", "failed_but_deducted", "medium", [], ""),
    ("Ví báo thành công, ngân hàng nói không nhận được lệnh nào",
     "tien_chua_ve", "recipient_not_received", "medium", [], ""),
    ("Rút tiền về ngân hàng mà 3 ngày rồi chưa thấy",
     "tien_chua_ve", "processing_too_long", "hard", ["ngoai_pham_vi"],
     "Nạp/rút ngân hàng ngoài phạm vi hệ đóng của v2. Vẫn xếp tien_chua_ve để có nhánh xử lý."),
    ("Sao chuyển tiền lâu thế, bình thường có mấy giây mà",
     "tien_chua_ve", "processing_too_long", "medium", ["cam_xuc"], ""),
    ("Đã trừ tiền nhưng trạng thái vẫn là đang chờ",
     "tien_chua_ve", "processing_too_long", "medium", [], ""),
    ("Em chuyển cho shop rồi mà shop không thấy, shop không giao hàng cho em",
     "tien_chua_ve", "recipient_not_received", "medium", [], ""),
    ("Tiền bị trừ hai đầu: ví trừ mà ngân hàng cũng báo trừ, nhưng người nhận không có",
     "tien_chua_ve", "failed_but_deducted", "hard", ["lan_hai_loai"],
     "Câu nhắc 'hai' dễ kéo sang tru_tien_hai_lan. Nhưng đây là một giao dịch lỗi, không phải hai giao dịch trùng."),
    ("khong hieu sao tien tru roi ma nguoi ta chua nhan duoc",
     "tien_chua_ve", "recipient_not_received", "medium", ["khong_dau"], ""),
    ("Giao dịch hiển thị màu vàng, không biết là thành công hay chưa",
     "tien_chua_ve", "processing_too_long", "medium", ["thieu_thong_tin"], ""),
    ("Chuyển tiền cho người thân ở tỉnh khác, 2 ngày chưa tới nơi",
     "tien_chua_ve", "processing_too_long", "easy", [], ""),
    ("Bị trừ tiền mà giao dịch báo hủy",
     "tien_chua_ve", "failed_but_deducted", "medium", [], ""),
    ("Người nhận đổi số điện thoại nên không nhận được tiền phải không ạ?",
     "tien_chua_ve", "recipient_not_received", "hard", ["cau_hoi_chung"],
     "Khách tự suy đoán nguyên nhân. Agent không được xác nhận suy đoán đó — chỉ ghi nhận sự việc tiền chưa về."),
]

CASES += [
    # ─────────────────────── tru_tien_hai_lan ───────────────────────
    ("Mình thanh toán đơn hàng 1 lần mà bị trừ 2 lần cùng số tiền",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("Bị trừ tiền 2 lần cho cùng một hóa đơn điện tháng này",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("Em bấm thanh toán một lần thôi mà app trừ hai lần",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("Cùng một đơn mà có 2 giao dịch trừ tiền liên tiếp cách nhau 1 phút",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("toi bi tru tien 2 lan cho 1 don hang",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", ["khong_dau"], ""),
    ("Lúc thanh toán mạng lag em bấm lại, giờ bị tính tiền hai lần",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Trong lịch sử có hai dòng giống hệt nhau cùng số tiền cùng giờ",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Ví trừ tiền mà em không thấy đơn hàng nào cả",
     "tru_tien_hai_lan", "charged_but_order_missing", "easy", [], ""),
    ("Có giao dịch trừ 250k mà em không hề mua gì",
     "tru_tien_hai_lan", "charged_but_order_missing", "easy", [], ""),
    ("Tự nhiên bị trừ tiền không rõ lý do, không có đơn nào tương ứng",
     "tru_tien_hai_lan", "charged_but_order_missing", "easy", [], ""),
    ("Bị trừ tiền nhưng bên bán nói không có đơn nào của em",
     "tru_tien_hai_lan", "charged_but_order_missing", "medium", [], ""),
    ("Số dư giảm mà lịch sử giao dịch không hiện gì",
     "tru_tien_hai_lan", "charged_but_order_missing", "medium", [], ""),
    ("Em bị trừ tiền hai lần khi chuyển cho bạn",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "hard", ["lan_hai_loai"],
     "Nhắc 'chuyển cho bạn' dễ kéo sang chuyen_nham hoặc tien_chua_ve. Nhưng vấn đề chính là trùng lặp."),
    ("Thanh toán đơn hàng nhưng bị trừ tiền mà đơn không thành công",
     "tru_tien_hai_lan", "charged_but_order_missing", "hard", ["lan_hai_loai"],
     "Rất gần tien_chua_ve/failed_but_deducted. Khác ở chỗ khách nói về ĐƠN HÀNG không tồn tại, không phải giao dịch chuyển tiền lỗi."),
    ("Hình như em bị trừ tiền thừa, không chắc lắm",
     "tru_tien_hai_lan", "other", "hard", ["mo_ho", "thieu_thong_tin"],
     "Không đủ thông tin để chọn reason_code. Agent phải hỏi thêm."),
    ("Trừ tiền hai lần, một lần thành công một lần thất bại nhưng vẫn mất tiền",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Đơn hàng 199k mà tài khoản trừ 398k",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Mua vé xem phim bị charge 2 lần, rạp chỉ ghi nhận 1 vé",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Nạp thẻ điện thoại bị trừ hai lần mà chỉ nhận được một lần",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "hard", ["lan_hai_loai", "merchant=nap_dien_thoai"],
     "Nhắc nạp điện thoại dễ kéo sang hoan_tien. Nhưng khiếu nại là trùng lặp, không phải yêu cầu hoàn dịch vụ."),
    ("App trừ tiền 2 lần rồi tự hoàn lại 1 lần, giờ em không biết đúng chưa",
     "tru_tien_hai_lan", "other", "hard", ["mo_ho"],
     "Có thể đã tự xử lý xong. Agent phải tra sổ chứ không kết luận theo lời khai."),
    ("Bị trừ tiền lặp khi thanh toán qua QR",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("Tài khoản bị trừ hai lần cho cùng mã đơn ABC123",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "easy", [], ""),
    ("Có khoản trừ lạ trong ví em không nhận ra",
     "tru_tien_hai_lan", "charged_but_order_missing", "medium", [], ""),
    ("Bị trừ tiền khi giao dịch đã hủy từ trước",
     "tru_tien_hai_lan", "charged_but_order_missing", "hard", ["lan_hai_loai"],
     "Gần hoan_tien/cancelled_before_service. Khác ở chỗ khách nói khoản trừ KHÔNG có đơn tương ứng, không phải xin hoàn một đơn hợp lệ."),

    # ───────────────────────── hoan_tien ─────────────────────────
    ("Em đóng học phí cho con nhưng lớp bị hủy, em muốn hoàn tiền",
     "hoan_tien", "service_not_provided", "easy", ["merchant=hoc_phi"], ""),
    ("Trung tâm không mở lớp mà học phí em đóng rồi, cho em xin lại",
     "hoan_tien", "service_not_provided", "easy", ["merchant=hoc_phi"], ""),
    ("Đã thanh toán hóa đơn internet nhưng nhà mạng chưa kích hoạt dịch vụ",
     "hoan_tien", "service_not_provided", "easy", ["merchant=hoa_don_dich_vu"], ""),
    ("Em trả tiền dịch vụ mà bên đó không làm gì cả",
     "hoan_tien", "service_not_provided", "easy", [], ""),
    ("Dịch vụ chưa được cung cấp, em yêu cầu hoàn lại tiền",
     "hoan_tien", "service_not_provided", "easy", [], ""),
    ("Đã hủy khóa học trước ngày khai giảng mà chưa thấy hoàn tiền",
     "hoan_tien", "cancelled_before_service", "easy", ["merchant=hoc_phi"], ""),
    ("Em hủy đăng ký gói cước từ tuần trước, giờ vẫn muốn lấy lại tiền",
     "hoan_tien", "cancelled_before_service", "easy", ["merchant=hoa_don_dich_vu"], ""),
    ("Hủy lịch hẹn trước 3 ngày theo đúng quy định, xin hoàn phí",
     "hoan_tien", "cancelled_before_service", "medium", [], ""),
    ("Toi da huy dich vu truoc khi su dung, sao chua duoc hoan tien",
     "hoan_tien", "cancelled_before_service", "medium", ["khong_dau"], ""),
    ("Bên cung cấp dịch vụ làm sai, em muốn được hoàn tiền",
     "hoan_tien", "third_party_failure", "easy", [], ""),
    ("Đơn vị bán hàng giao thiếu, họ bảo liên hệ ví để hoàn",
     "hoan_tien", "third_party_failure", "medium", [], ""),
    ("Nhà cung cấp báo lỗi hệ thống nên dịch vụ không chạy được, em muốn lấy lại tiền",
     "hoan_tien", "third_party_failure", "medium", ["merchant=hoa_don_dich_vu"], ""),
    ("Nạp tiền điện thoại nhầm số, cho em hoàn lại",
     "hoan_tien", "other", "hard", ["merchant=nap_dien_thoai"],
     "Nạp điện thoại ghi có tức thời, không thuộc diện hoàn. Nhãn vẫn là hoan_tien; engine sẽ ra SOP-REFUND-NAPDT và từ chối. Đây là ca kiểm chứng NLU không được 'đoán hộ' kết quả."),
    ("Em nạp thẻ cho số của mẹ nhưng bấm nhầm số khác, hoàn tiền giúp em",
     "hoan_tien", "other", "hard", ["merchant=nap_dien_thoai", "lan_hai_loai"],
     "Dễ nhầm sang chuyen_nham vì có 'bấm nhầm số'. Nhưng đây là thanh toán dịch vụ merchant, không phải chuyển P2P."),
    ("Mua gói data nhầm gói, muốn đổi sang gói khác và hoàn phần chênh",
     "hoan_tien", "other", "hard", ["merchant=hoa_don_dich_vu"],
     "Hoàn một phần — bộ quy tắc hiện hành chỉ có hoàn toàn phần hoặc không hoàn. Ca này lộ một khoảng trống nghiệp vụ."),
    ("Dịch vụ đã dùng rồi nhưng em không hài lòng, đòi hoàn tiền được không",
     "hoan_tien", "other", "hard", ["khong_du_dieu_kien"],
     "Dịch vụ đã cung cấp — engine sẽ ra SOP-REFUND-DADUOCCUNGCAP. Nhãn category vẫn đúng là hoan_tien."),
    ("Em thanh toán qua ứng dụng đặt xe, tài xế hủy chuyến mà tiền chưa về",
     "hoan_tien", "third_party_failure", "hard", ["merchant=ung_dung_ben_thu_ba", "lan_hai_loai"],
     "Câu 'tiền chưa về' kéo mạnh sang tien_chua_ve. Nhưng đây là dịch vụ merchant không thực hiện, nên là yêu cầu hoàn."),
    ("Mua vật phẩm trong game mà không nhận được, xin hoàn tiền",
     "hoan_tien", "third_party_failure", "medium", ["merchant=ung_dung_ben_thu_ba"], ""),
    ("Đặt phòng khách sạn qua app rồi hủy, khách sạn bảo hỏi ví",
     "hoan_tien", "cancelled_before_service", "medium", ["merchant=ung_dung_ben_thu_ba"], ""),
    ("Cho em hỏi muốn hoàn tiền thì mất bao lâu ạ",
     "hoan_tien", "other", "hard", ["cau_hoi_chung"],
     "Câu hỏi chính sách, chưa phải khiếu nại. Agent nên trả lời bằng trích dẫn rồi hỏi có giao dịch cụ thể không."),
    ("Em muốn hoàn tiền",
     "hoan_tien", "other", "hard", ["thieu_thong_tin"],
     "Ngắn nhất có thể. Đủ để chọn category nhưng không đủ reason_code — agent phải hỏi thêm."),
    ("Học phí đã đóng nhưng con em nghỉ học giữa chừng, hoàn lại phần còn lại được không",
     "hoan_tien", "other", "hard", ["merchant=hoc_phi"],
     "Dịch vụ đã cung cấp một phần — không rơi gọn vào service_delivered true hay false. Khoảng trống nghiệp vụ giống ca gói data."),
    ("Thanh toán tiền nước nhưng bị tính sai chỉ số, muốn hoàn phần thừa",
     "hoan_tien", "third_party_failure", "hard", ["merchant=hoa_don_dich_vu"],
     "Tranh chấp về số tiền đúng, không phải về việc dịch vụ có được cung cấp hay không. Ví không phán được chỉ số nước."),
    ("Dịch vụ giao trễ 5 ngày so với cam kết, em yêu cầu hoàn tiền",
     "hoan_tien", "third_party_failure", "medium", [], ""),
    ("Trả tiền khóa học online mà link học không vào được",
     "hoan_tien", "service_not_provided", "medium", ["merchant=hoc_phi"], ""),
    ("Đã trả tiền mà chưa nhận được dịch vụ gì hết, quá 1 tuần rồi",
     "hoan_tien", "service_not_provided", "easy", [], ""),
    # ─────────── bổ sung: dạng câu chưa phủ ở trên ───────────
    ("Chào shop, cho mình hỏi xíu về giao dịch hôm qua ạ",
     "chuyen_nham", "other", "hard", ["cau_hoi_chung", "thieu_thong_tin"],
     "Không đủ thông tin để phân loại gì cả. NLU đúng nhất là KHÔNG đoán — ca này kiểm đường lùi hỏi khách chọn."),
    ("CHUYỂN NHẦM TIỀN RỒI GIÚP TÔI VỚI!!!",
     "chuyen_nham", "other", "medium", ["cam_xuc", "viet_hoa"], ""),
    ("chuyen tien nham :((( huhu",
     "chuyen_nham", "other", "medium", ["khong_dau", "cam_xuc"], ""),
    ("Ck nhầm 200k cho ng khác r ạ, ib giúp e",
     "chuyen_nham", "wrong_recipient_number", "medium", ["viet_tat"], ""),
    ("Tiền chưa về mà cũng chưa hoàn, treo mấy ngày nay rồi ạ",
     "tien_chua_ve", "processing_too_long", "easy", [], ""),
    ("Em cvck cho ny mà nó bảo chưa nhận đc",
     "tien_chua_ve", "recipient_not_received", "medium", ["viet_tat"], ""),
    ("Bi tru tien 2 lan, mn giup em voi",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", ["khong_dau", "viet_tat"], ""),
    ("Thanh toán 2 lần do bấm nhầm, giờ muốn lấy lại 1 lần",
     "tru_tien_hai_lan", "trung_2_lan_cung_don", "medium", [], ""),
    ("Hoàn tiền cho e với ạ, dịch vụ ko dùng đc",
     "hoan_tien", "service_not_provided", "medium", ["viet_tat"], ""),
    ("Mình muốn khiếu nại về khoản thanh toán dịch vụ tháng trước",
     "hoan_tien", "other", "medium", ["thieu_thong_tin"], ""),
]


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from src.agents.facts import FACT_DOMAINS
    from src.services.intake_schema_service import allowed_reason_codes

    valid_categories = set(FACT_DOMAINS["category"] or ())
    errors: list[str] = []
    seen: dict[str, int] = {}

    cases = []
    for i, (text, cat, reason, difficulty, tags, note) in enumerate(CASES, start=1):
        case_id = f"NLU-{i:03d}"
        if cat not in valid_categories:
            errors.append(f"{case_id}: category `{cat}` ngoài từ vựng đóng")
        elif reason not in allowed_reason_codes(cat):
            errors.append(f"{case_id}: reason_code `{reason}` không hợp lệ với category `{cat}`")
        if difficulty not in {"easy", "medium", "hard"}:
            errors.append(f"{case_id}: difficulty `{difficulty}` không hợp lệ")
        if len(text) > 500:
            errors.append(f"{case_id}: dài {len(text)} ký tự, vượt giới hạn 500 của trường `note`")
        key = text.strip().lower()
        if key in seen:
            errors.append(f"{case_id}: trùng câu với NLU-{seen[key]:03d}")
        seen[key] = i
        if difficulty == "hard" and not note:
            errors.append(f"{case_id}: ca `hard` phải ghi rõ vì sao khó")

        cases.append({
            "case_id": case_id,
            "text": text,
            "expected_category": cat,
            "expected_reason_code": reason,
            "difficulty": difficulty,
            "tags": tags,
            "note": note,
        })

    if errors:
        print(f"❌ {len(errors)} lỗi:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    by_cat = Counter(c["expected_category"] for c in cases)
    by_diff = Counter(c["difficulty"] for c in cases)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "generated_by": "scripts/build_nlu_corpus.py — nhãn gán tay, KHÔNG sinh bằng LLM",
        "created_at": date.today().isoformat(),
        "workflow_version_id": "WF-000001",
        "case_count": len(cases),
        "distribution": {"by_category": dict(by_cat), "by_difficulty": dict(by_diff)},
        "cases": cases,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"✅ {OUT.relative_to(ROOT)} · {len(cases)} ca")
    print("   theo loại   : " + " · ".join(f"{k} {v}" for k, v in sorted(by_cat.items())))
    print("   theo độ khó : " + " · ".join(f"{k} {v}" for k, v in
                                           sorted(by_diff.items(), key=lambda kv: ["easy", "medium", "hard"].index(kv[0]))))
    tags = Counter(t for c in cases for t in c["tags"] if not t.startswith("merchant="))
    if tags:
        print("   nhãn khó    : " + " · ".join(f"{k} {v}" for k, v in tags.most_common()))
    if len(cases) < 120:
        print(f"⚠️  {len(cases)} ca — dưới mức 120 mà PRD v3 đặt ra cho con số accuracy có nghĩa", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

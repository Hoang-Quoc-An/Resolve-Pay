"""Dịch vụ NLU phân loại mô tả sự cố — Role 1 (Huy).

Đặc tả: `docs/03-ky-thuat/03-ai-rag-va-quan-sat.md` §1 · ADR-007.

Hợp đồng:
- Input: note (<= 500 ký tự), transaction_context (tuỳ chọn)
- Output: category, reason_code, confidence, evidence_span

Nguyên tắc:
- `category` bắt buộc thuộc `FACT_DOMAINS["category"]` (4 giá trị đóng).
- `reason_code` bắt buộc thuộc `allowed_reason_codes(category)`.
- Output NLU chỉ là đề xuất — Agent chốt lại bằng mô tả hành vi, khách xác nhận.
- `confidence` ghi vào form_data để đánh giá, không dùng làm điều kiện rẽ nhánh.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from src.agents.facts import FACT_DOMAINS
from src.services.intake_schema_service import allowed_reason_codes

VALID_CATEGORIES: set[str] = set(FACT_DOMAINS["category"] or ())

BEHAVIORAL_DESCRIPTIONS: dict[str, str] = {
    "chuyen_nham": "Mình hiểu là bạn chuyển nhầm tiền cho người khác hoặc nghi ngờ bị lừa đảo, đúng không?",
    "tien_chua_ve": "Mình hiểu là bạn chuyển tiền nhưng người nhận chưa nhận được (hoặc giao dịch bị lỗi/đang treo), đúng không?",
    "tru_tien_hai_lan": "Mình hiểu là bạn bị trừ tiền hai lần hoặc bị trừ tiền khi đơn hàng không tồn tại, đúng không?",
    "hoan_tien": "Mình hiểu là bạn yêu cầu hoàn tiền cho dịch vụ (chưa được cung cấp, đã hủy trước hạn hoặc có sự cố), đúng không?",
}

BEHAVIORAL_BY_REASON: dict[str, str] = {
    "wrong_recipient_number": "Mình hiểu là bạn nhập nhầm số tài khoản/số điện thoại người nhận, đúng không?",
    "wrong_person": "Mình hiểu là bạn chuyển nhầm cho người khác trong danh bạ/danh sách, đúng không?",
    "suspected_scam": "Mình hiểu là bạn nghi ngờ giao dịch chuyển tiền này bị lừa đảo, đúng không?",
    "recipient_not_received": "Mình hiểu là bạn đã chuyển tiền nhưng phía người nhận báo chưa nhận được, đúng không?",
    "failed_but_deducted": "Mình hiểu là giao dịch báo lỗi/thất bại nhưng ví của bạn vẫn bị trừ tiền, đúng không?",
    "processing_too_long": "Mình hiểu là giao dịch chuyển tiền của bạn bị treo hoặc xử lý quá lâu, đúng không?",
    "trung_2_lan_cung_don": "Mình hiểu là bạn bị trừ tiền 2 lần cho cùng một giao dịch/đơn hàng, đúng không?",
    "charged_but_order_missing": "Mình hiểu là ví của bạn bị trừ tiền nhưng không có đơn hàng tương ứng, đúng không?",
    "service_not_provided": "Mình hiểu là bạn đã thanh toán nhưng dịch vụ chưa được cung cấp, đúng không?",
    "cancelled_before_service": "Mình hiểu là bạn đã hủy dịch vụ/khóa học trước ngày dùng và muốn xin hoàn tiền, đúng không?",
    "third_party_failure": "Mình hiểu là đơn vị cung cấp dịch vụ bị lỗi/giao thiếu và bạn muốn hoàn tiền, đúng không?",
    "other": "Mình hiểu bạn đang gặp sự cố với giao dịch này, đúng không?",
}


def remove_accents(input_str: str) -> str:
    """Loại bỏ dấu tiếng Việt để so khớp không dấu."""
    nfkd_form = unicodedata.normalize("NFKD", input_str)
    no_accent = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
    return no_accent.replace("đ", "d").replace("Đ", "D")


def normalize_text(text: str) -> str:
    """Chuẩn hóa văn bản tiếng Việt: viết thường, mở rộng viết tắt thông dụng."""
    t = text.lower().strip()
    replacements = [
        (r"\bck\b", "chuyen khoan"),
        (r"\bcvck\b", "chuyen khoan"),
        (r"\bstk\b", "so tai khoan"),
        (r"\bsdt\b", "so dien thoai"),
        (r"\bny\b", "nguoi yeu"),
        (r"\br\b", "roi"),
        (r"\be\b", "em"),
        (r"\bko\b", "khong"),
        (r"\bdc\b", "duoc"),
        (r"\bđc\b", "duoc"),
        (r"\bk\b", "khong"),
        (r"\bhuhu\b", ""),
    ]
    for pattern, repl in replacements:
        t = re.sub(pattern, repl, t)
    return t


@dataclass
class NLUClassification:
    category: str
    reason_code: str
    confidence: float
    evidence_span: list[int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "reason_code": self.reason_code,
            "confidence": round(self.confidence, 2),
            "evidence_span": self.evidence_span,
        }


@dataclass
class CustomerNLUClassification(NLUClassification):
    """Hợp đồng tương thích cho client R4 cũ.

    Phân loại vẫn đi qua một hàm chuẩn duy nhất; trường xác nhận chỉ là phần
    trình bày để UI hỏi lại khách trước khi tạo khiếu nại.
    """

    confirmation_message: str = ""

    def model_dump(self) -> dict[str, Any]:
        return {**self.to_dict(), "confirmation_message": self.confirmation_message}


def _find_evidence_span(text: str, keywords: list[str]) -> list[int]:
    """Tìm vị trí [start, end] của đoạn từ khóa nổi bật trong văn bản gốc."""
    lower_text = text.lower()
    no_acc_text = remove_accents(lower_text)

    for kw in keywords:
        kw_lower = kw.lower()
        idx = lower_text.find(kw_lower)
        if idx != -1:
            return [idx, idx + len(kw)]

        kw_no_acc = remove_accents(kw_lower)
        idx = no_acc_text.find(kw_no_acc)
        if idx != -1:
            return [idx, idx + len(kw_no_acc)]

    return [0, min(len(text), 50)]


def classify_complaint_text(note: str, transaction_context: dict[str, Any] | None = None) -> NLUClassification:
    """Phân loại nội dung khiếu nại sang (category, reason_code, confidence, evidence_span)."""
    raw_text = note.strip()
    if not raw_text:
        return NLUClassification(
            category="chuyen_nham",
            reason_code="other",
            confidence=0.1,
            evidence_span=[0, 0],
        )

    norm_text = normalize_text(raw_text)
    no_acc = remove_accents(norm_text)

    # 1. Điểm số cho từng category
    scores: dict[str, float] = {
        "chuyen_nham": 0.0,
        "tien_chua_ve": 0.0,
        "tru_tien_hai_lan": 0.0,
        "hoan_tien": 0.0,
    }
    matched_evidences: dict[str, list[str]] = {
        "chuyen_nham": [],
        "tien_chua_ve": [],
        "tru_tien_hai_lan": [],
        "hoan_tien": [],
    }

    # ─────────────────────────────────────────────────────────────
    # Patterns & Keywords cho Category: tru_tien_hai_lan
    # ─────────────────────────────────────────────────────────────
    tru_tien_2_lan_patterns = [
        (r"tru\s*(tien)?\s*(2|hai)\s*lan", 10.0),
        (r"charge\s*(2|hai)\s*lan", 10.0),
        (r"thanh toan\s*(2|hai)\s*lan", 10.0),
        (r"tinh tien\s*(2|hai)\s*lan", 10.0),
        (r"tru tien lap", 10.0),
        (r"tru tien trung", 10.0),
        (r"2 giao dich tru tien lien tiep", 9.0),
        (r"hai dong giong het nhau", 9.0),
        (r"bam lai.*tinh tien hai lan", 9.0),
        (r"bam 1 lan.*tru 2 lan", 10.0),
        (r"bam mot lan.*tru hai lan", 10.0),
        (r"199k.*398k", 9.0),
        (r"tru tien thua", 7.0),
        (r"tru tien.*khong thay don", 9.0),
        (r"khong he mua gi", 8.0),
        (r"khong co don nao", 8.0),
        (r"khong co don tuong ung", 8.0),
        (r"khoan tru la", 8.0),
        (r"lich su.*khong hien gi", 7.0),
        (r"giao dich da huy tu truoc.*tru tien", 8.0),
        (r"tru tien khi giao dich da huy", 8.0),
        (r"nhan duoc mot lan.*tru hai lan", 9.0),
        (r"don hang.*tru tien ma don khong thanh cong", 10.0),
        (r"don khong thanh cong", 9.0),
    ]

    for pat, score in tru_tien_2_lan_patterns:
        match = re.search(pat, no_acc)
        if match:
            scores["tru_tien_hai_lan"] += score
            matched_evidences["tru_tien_hai_lan"].append(match.group(0))

    # ─────────────────────────────────────────────────────────────
    # Patterns & Keywords cho Category: hoan_tien
    # ─────────────────────────────────────────────────────────────
    hoan_tien_patterns = [
        (r"hoan lai tien", 7.0),
        (r"xin hoan tien", 8.0),
        (r"muon hoan tien", 8.0),
        (r"yeu cau hoan", 8.0),
        (r"doi hoan tien", 8.0),
        (r"muon lay lai tien", 6.0),
        (r"xin lai tien", 6.0),
        (r"hoan tien", 6.0),
        (r"hoan phi", 7.0),
        (r"hoan phan chenh", 8.0),
        (r"hoan phan con lai", 8.0),
        (r"hoan phan thua", 8.0),
        (r"de hoan", 6.0),
        (r"dich vu chua duoc cung cap", 10.0),
        (r"chua duoc cung cap", 8.0),
        (r"chua nhan duoc dich vu", 8.0),
        (r"chua kich hoat dich vu", 8.0),
        (r"ben do khong lam gi", 7.0),
        (r"lop bi huy", 8.0),
        (r"trung tam khong mo lop", 8.0),
        (r"khong mo lop", 8.0),
        (r"huy khoa hoc", 8.0),
        (r"huy dang ky", 8.0),
        (r"huy lich hen", 8.0),
        (r"huy dich vu truoc khi", 8.0),
        (r"tai xe huy chuyen", 8.0),
        (r"giao thieu", 8.0),
        (r"don vi ban hang giao thieu", 9.0),
        (r"ben cung cap dich vu lam sai", 8.0),
        (r"nha cung cap bao loi", 8.0),
        (r"vat pham.*game.*khong nhan duoc", 8.0),
        (r"khach san bao hoi vi", 8.0),
        (r"dat phong khach san.*huy", 8.0),
        (r"nap tien dien thoai nham so", 8.0),
        (r"nap the.*nham so.*hoan tien", 8.0),
        (r"mua goi data nham", 8.0),
        (r"nghi hoc giua chung", 7.0),
        (r"tinh sai chi so", 7.0),
        (r"giao tre 5 ngay", 7.0),
        (r"link hoc khong vao duoc", 7.0),
        (r"khoan thanh toan dich vu", 4.0),
    ]

    for pat, score in hoan_tien_patterns:
        match = re.search(pat, no_acc)
        if match:
            scores["hoan_tien"] += score
            matched_evidences["hoan_tien"].append(match.group(0))

    # ─────────────────────────────────────────────────────────────
    # Patterns & Keywords cho Category: chuyen_nham
    # ─────────────────────────────────────────────────────────────
    chuyen_nham_patterns = [
        (r"chuyen nham", 8.0),
        (r"nham so dien thoai", 9.0),
        (r"nhap nham so", 9.0),
        (r"go nham so", 9.0),
        (r"sai mot so cuoi", 9.0),
        (r"dinh them so", 8.0),
        (r"sai mot chu so", 8.0),
        (r"thieu mat so 0", 8.0),
        (r"sdt nguoi nhan.*09xx", 8.0),
        (r"nham nguoi", 9.0),
        (r"chuyen sai nguoi", 9.0),
        (r"nguoi khong quen", 7.0),
        (r"nguoi la", 6.0),
        (r"hai chi lan", 9.0),
        (r"cung ten voi nguoi", 9.0),
        (r"nguoi trong danh sach gan day", 8.0),
        (r"chuyen cho nguoi cu", 8.0),
        (r"tai khoan goi y san", 8.0),
        (r"lua dao", 9.0),
        (r"bi lua", 9.0),
        (r"bi du", 8.0),
        (r"lua chuyen tien", 10.0),
        (r"tu xung nhan vien", 9.0),
        (r"fanpage.*chan luon", 9.0),
        (r"trung thuong", 8.0),
        (r"shop tren tiktok.*hang gia", 8.0),
        (r"bi hack tai khoan", 9.0),
        (r"ke gian chuyen", 9.0),
        (r"doi y", 6.0),
        (r"chuyen dung nguoi.*muon lay lai", 8.0),
        (r"khong phai nguoi minh can gui", 8.0),
        (r"dia chi vi", 5.0),
        (r"vi cua em trai thay vi", 8.0),
        (r"nguoi nhan la ai em cung khong biet", 8.0),
        (r"nguoi nhan dong y tra lai", 8.0),
        (r"ten khac voi ten em dinh gui", 8.0),
    ]

    for pat, score in chuyen_nham_patterns:
        match = re.search(pat, no_acc)
        if match:
            scores["chuyen_nham"] += score
            matched_evidences["chuyen_nham"].append(match.group(0))

    # ─────────────────────────────────────────────────────────────
    # Patterns & Keywords cho Category: tien_chua_ve
    # ─────────────────────────────────────────────────────────────
    tien_chua_ve_patterns = [
        (r"chua nhan duoc", 6.0),
        (r"chua thay tien", 7.0),
        (r"chua co tien", 6.0),
        (r"chua thay ve", 7.0),
        (r"chua ve", 6.0),
        (r"tien chua ve", 9.0),
        (r"khong nhan duoc dong nao", 8.0),
        (r"ben ban bao chua nhan", 7.0),
        (r"nguoi ban bao chua nhan", 7.0),
        (r"nguoi nhan noi.*khong nhan", 7.0),
        (r"giao dich bao loi.*van.*tru", 9.0),
        (r"bao loi nhung tien van bi tru", 10.0),
        (r"that bai ma so du van giam", 9.0),
        (r"that bai nhung van tru tien", 10.0),
        (r"khong thanh cong nhung.*bi tru", 9.0),
        (r"loi mang.*tien mat.*nguoi nhan khong co", 9.0),
        (r"dang xu ly", 6.0),
        (r"treo o trang thai", 8.0),
        (r"bi treo", 7.0),
        (r"chua xong sau \d+ tieng", 8.0),
        (r"chuyen lien ngan hang.*cham", 7.0),
        (r"tien cua em di dau", 6.0),
        (r"hoc phi.*truong bao chua thu", 8.0),
        (r"tien dien.*dien luc bao chua", 8.0),
        (r"tien chua ve tai khoan", 8.0),
        (r"tien tru roi ma khong thay hoan", 7.0),
        (r"ngan hang noi khong nhan duoc", 7.0),
        (r"rut tien ve ngan hang", 7.0),
        (r"sao chuyen tien lau the", 7.0),
        (r"trang thai van la dang cho", 7.0),
        (r"shop khong thay.*khong giao hang", 7.0),
        (r"vi tru ma ngan hang cung bao tru", 8.0),
        (r"hien thi mau vang", 6.0),
        (r"o tinh khac.*chua toi", 6.0),
        (r"giao dich bao huy", 8.0),
        (r"bao huy", 6.0),
        (r"doi so dien thoai nen khong nhan", 7.0),
        (r"tien khong ve ma cung khong hoan", 8.0),
    ]

    for pat, score in tien_chua_ve_patterns:
        match = re.search(pat, no_acc)
        if match:
            scores["tien_chua_ve"] += score
            matched_evidences["tien_chua_ve"].append(match.group(0))

    # ─────────────────────────────────────────────────────────────
    # Disambiguation Rules / Context Weighting
    # ─────────────────────────────────────────────────────────────
    if "tai xe huy" in no_acc or "dat xe" in no_acc or "khach san" in no_acc or "giao thieu" in no_acc:
        scores["hoan_tien"] += 8.0
        scores["tien_chua_ve"] = max(0.0, scores["tien_chua_ve"] - 5.0)

    if "nap the" in no_acc or "nap dien thoai" in no_acc or "nap tien dien thoai" in no_acc:
        if "2 lan" in no_acc or "hai lan" in no_acc:
            scores["tru_tien_hai_lan"] += 8.0
        elif "nham" in no_acc or "hoan" in no_acc:
            scores["hoan_tien"] += 8.0

    if ("chua thu" in no_acc or "chua nhan" in no_acc) and (
        "truong bao" in no_acc or "dien luc" in no_acc or "chuyen tien hoc phi" in no_acc
    ):
        scores["tien_chua_ve"] += 8.0
        scores["hoan_tien"] = max(0.0, scores["hoan_tien"] - 5.0)

    if ("tru tien hai lan" in no_acc or "tru tien 2 lan" in no_acc) and (
        "chuyen cho" in no_acc or "don hang" in no_acc or "thanh toan" in no_acc
    ):
        scores["tru_tien_hai_lan"] += 10.0

    if "vi tru ma ngan hang" in no_acc or "hai dau" in no_acc:
        scores["tien_chua_ve"] += 10.0
        scores["tru_tien_hai_lan"] = 0.0

    if "hoc phi" in no_acc and (
        "lop bi huy" in no_acc or "nghi hoc" in no_acc or "hoan" in no_acc or "xin lai" in no_acc
    ):
        scores["hoan_tien"] += 10.0

    if "tiktok" in no_acc or "facebook" in no_acc or "fanpage" in no_acc or "lua dao" in no_acc:
        if "chuyen" in no_acc or "dat coc" in no_acc or "chuyen tien" in no_acc:
            scores["chuyen_nham"] += 10.0

    if "cho minh hoi xiu" in no_acc or "chao shop" in no_acc:
        scores["chuyen_nham"] += 0.5

    best_category = max(scores, key=lambda k: scores[k])
    best_score = scores[best_category]

    if best_score < 0.5:
        return NLUClassification(
            category="chuyen_nham",
            reason_code="other",
            confidence=0.2,
            evidence_span=[0, min(len(raw_text), 30)],
        )

    total_score = sum(scores.values())
    confidence = min(0.98, max(0.55, best_score / (total_score + 0.1)))

    # ─────────────────────────────────────────────────────────────
    # Reason Code Resolution
    # ─────────────────────────────────────────────────────────────
    reason_code = "other"

    if best_category == "chuyen_nham":
        if any(
            k in no_acc
            for k in [
                "lua dao",
                "bi lua",
                "bi du",
                "hack",
                "ke gian",
                "fanpage",
                "tiktok",
                "trung thuong",
                "xac minh",
                "gia mao",
                "lua",
            ]
        ):
            reason_code = "suspected_scam"
        elif any(
            k in no_acc
            for k in [
                "nhap sai so",
                "nham so",
                "so dien thoai",
                "sdt",
                "so tai khoan",
                "stk",
                "so vi",
                "dia chi vi",
                "mot so cuoi",
                "thieu mat so 0",
                "dinh them so",
                "09xx",
                "08xx",
                "copy so",
            ]
        ):
            reason_code = "wrong_recipient_number"
        elif any(
            k in no_acc
            for k in [
                "nham nguoi",
                "sai nguoi",
                "nguoi khac",
                "chi lan",
                "cung ten",
                "nguoi cu",
                "danh sach gan day",
                "goi y san",
                "vi cua em trai",
                "ten khac",
                "khong phai nguoi",
                "nguoi nhan dong y tra",
            ]
        ):
            reason_code = "wrong_person"
        else:
            reason_code = "other"

    elif best_category == "tien_chua_ve":
        if any(
            k in no_acc
            for k in [
                "bao loi",
                "that bai",
                "khong thanh cong",
                "loi mang",
                "giao dich bao huy",
                "bao huy",
                "ngan hang lien ket bi loi",
                "hai dau",
            ]
        ):
            reason_code = "failed_but_deducted"
        elif any(
            k in no_acc
            for k in [
                "dang xu ly",
                "bi treo",
                "treo",
                "lau the",
                "cham",
                "chua xong sau",
                "mau vang",
                "rut tien ve",
                "dang cho",
                "2 ngay chua toi",
                "sau 1 tuan",
                "may hom nay",
            ]
        ):
            reason_code = "processing_too_long"
        elif any(
            k in no_acc
            for k in [
                "chua nhan duoc",
                "chua thay tien",
                "chua thay",
                "khong nhan duoc",
                "chua thu duoc",
                "chua toi noi",
                "shop khong thay",
                "nguoi nhan noi",
                "ben ban bao chua",
            ]
        ):
            reason_code = "recipient_not_received"
        else:
            reason_code = "other"

    elif best_category == "tru_tien_hai_lan":
        if any(
            k in no_acc
            for k in [
                "khong co don",
                "khong he mua",
                "khong thay don",
                "khong nhan ra",
                "khoan tru la",
                "lich su.*khong hien",
                "da huy tu truoc",
                "tu nhien bi tru",
                "don khong thanh cong",
            ]
        ):
            reason_code = "charged_but_order_missing"
        elif any(
            k in no_acc
            for k in [
                "2 lan",
                "hai lan",
                "lap",
                "trung",
                "charge 2",
                "hai dong",
                "bam lai",
                "199k",
                "398k",
                "mua ve xem phim",
                "nap the dien thoai",
                "qr",
                "ma don",
            ]
        ):
            reason_code = "trung_2_lan_cung_don"
        else:
            reason_code = "other"

    elif best_category == "hoan_tien":
        if any(
            k in no_acc
            for k in [
                "huy",
                "huy khoa hoc",
                "huy dang ky",
                "huy lich hen",
                "huy dich vu",
                "dat phong.*huy",
            ]
        ):
            reason_code = "cancelled_before_service"
        elif any(
            k in no_acc
            for k in [
                "ben cung cap.*lam sai",
                "giao thieu",
                "nha cung cap bao loi",
                "tai xe huy",
                "game.*khong nhan",
                "khach san bao hoi vi",
                "tinh sai chi so",
                "giao tre",
            ]
        ):
            reason_code = "third_party_failure"
        elif any(
            k in no_acc
            for k in [
                "chua duoc cung cap",
                "khong mo lop",
                "lop bi huy",
                "chua kich hoat",
                "khong lam gi",
                "chua nhan duoc dich vu",
                "link hoc khong vao",
            ]
        ):
            reason_code = "service_not_provided"
        else:
            reason_code = "other"

    allowed = allowed_reason_codes(best_category)
    if reason_code not in allowed:
        reason_code = "other" if "other" in allowed else next(iter(allowed))

    evidences = matched_evidences[best_category]
    evidence_span = _find_evidence_span(raw_text, evidences)

    return NLUClassification(
        category=best_category,
        reason_code=reason_code,
        confidence=confidence,
        evidence_span=evidence_span,
    )


def classify_customer_note(note: str) -> CustomerNLUClassification:
    """Compatibility entry point used by the former R4 UI/API contract.

    Keep it as a thin adapter instead of maintaining a second rule set: the
    canonical classifier remains :func:`classify_complaint_text`.
    """
    classification = classify_complaint_text(note)
    return CustomerNLUClassification(
        category=classification.category,
        reason_code=classification.reason_code,
        confidence=classification.confidence,
        evidence_span=classification.evidence_span,
        confirmation_message=(
            get_behavioral_description(classification.category)
            if classification.reason_code == "other"
            else get_behavioral_description(classification.category, classification.reason_code)
        ),
    )


def get_behavioral_description(category: str, reason_code: str | None = None) -> str:
    """Trả về câu mô tả hành vi trực quan để Agent chốt lại với khách hàng (ADR-007)."""
    if reason_code and reason_code in BEHAVIORAL_BY_REASON:
        return BEHAVIORAL_BY_REASON[reason_code]
    return BEHAVIORAL_DESCRIPTIONS.get(
        category,
        "Mình hiểu bạn đang gặp sự cố và muốn yêu cầu hỗ trợ xử lý giao dịch này, đúng không?",
    )

# Nguồn văn bản chính sách

Thư mục này chứa **văn bản gốc** mà mỗi `clause_code` trong [`../policies.yaml`](../policies.yaml) trích dẫn tới. Đặc tả: [`../../docs/03-ky-thuat/03-ai-rag-va-quan-sat.md`](../../docs/03-ky-thuat/03-ai-rag-va-quan-sat.md).

| Thư mục | `source_type` | Số điều khoản | Nguồn |
|---|---|---|---|
| `phap_ly/` | `phap_ly` | 4 | Văn bản QPPL rút từ bản `.doc` của [Công báo điện tử Chính phủ](https://congbao.chinhphu.vn/) |
| `sop_noi_bo/` | `sop_noi_bo` | 15 | Quy trình nội bộ **do nhóm soạn** |
| `chinh_sach_merchant/` | `chinh_sach_merchant` | 1 | Chính sách đơn vị bán hàng **do nhóm soạn** |

> **Đây là tài liệu của một đề tài học tập (FIN-05, nhóm T240).** Văn bản trong `sop_noi_bo/` và `chinh_sach_merchant/` do nhóm tự soạn cho một ví điện tử giả định — chúng **không phải** quy trình của bất kỳ tổ chức có thật nào và không có hiệu lực pháp lý. Chúng giữ `source_type` tương ứng, và khi trích cho khách **không viện dẫn số hiệu văn bản pháp luật** ([`19-policy-registry.md`](../../docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md) §3.3). Văn bản trong `phap_ly/` thì ngược lại: là bản sao nguyên văn từ Công báo, không do nhóm viết.

## Trạng thái

| | |
|---|---|
| Khung 8 văn bản / 16 điều khoản nội bộ | ✅ Dựng xong 23/08/2026 |
| 7 văn bản QPPL | ✅ Tải xong |
| `source_doc` + `anchor_text` cho **20/20** điều khoản | ✅ Đã gắn vào [`../policies.yaml`](../policies.yaml) |
| Anchor định vị được và duy nhất · câu chữ khớp registry | ✅ Kiểm bằng máy |
| Nội dung nghiệp vụ chi tiết | ✅ **17/17 mục đã điền** |
| Khoảng trống phát sinh khi soạn | 📋 Đánh giá theo governance trong [`Giao dịch và workflow`](../../docs/02-nghiep-vu/02-giao-dich-va-workflow.md) |

```bash
make docs-policy
```

Sinh lại [`_index.md`](_index.md) và **fail** khi: điều khoản thiếu `source_doc`/`anchor_text` · tệp nguồn không tồn tại · anchor không định vị được · anchor định vị **trùng** · câu chữ cho khách trong văn bản lệch `citation_customer`.

Tải lại toàn bộ văn bản QPPL:

```bash
.venv/bin/python scripts/fetch_policy_docs.py
```

## `phap_ly/` — đã tải, và vì sao là `.md` chứ không phải PDF

| Tệp | Văn bản | Hiệu lực từ | Điều khoản dùng tới |
|---|---|---|---|
| `vbhn-26-nhnn-thanh-toan-khong-dung-tien-mat.md` | Hợp nhất TT 15/2024 + TT 30/2025. **Điều 6** mang cả ba mốc 60 / 30 / 05 ngày | 01/07/2024 | `TT23-15A-THOIHIEU60` · `TT23-15A-SLA30` · `TT23-15A-BOIHOAN5` |
| `luat-91-2025-qh15-bvdlcn.md` | Luật Bảo vệ dữ liệu cá nhân. **Điều 7** hành vi bị nghiêm cấm | 01/01/2026 | `ND13-PDPA-KHONGTIETLO` |
| `tt-15-2024-nhnn.md` | Bản gốc trước hợp nhất | 01/07/2024 | (đối chiếu) |
| `nd-356-2025-cp.md` | Hướng dẫn Luật BVDLCN | 01/01/2026 | (đối chiếu) |
| `tt-40-2024-nhnn.md` | Trung gian thanh toán — **đúng loại hình ví điện tử** | 17/07/2024 | (đối chiếu) |
| `tt-17-2024-nhnn.md` | Tài khoản thanh toán, thay TT 23/2014 | 01/07/2024 | (đối chiếu) |
| `nd-52-2024-cp.md` | Thanh toán không dùng tiền mặt | 01/07/2024 | (đối chiếu) |

**PDF trên `datafiles.chinhphu.vn` không dùng được.** `52-nd-cp.signed.pdf` rút ra **0 ký tự** (bản scan có ký số); `17-nhnn.pdf` có text layer nhưng sai bảng mã TCVN3 — ra chuỗi rác kiểu `NGAN ILANG lu,t xudc`. Công báo đăng kèm bản **`.doc`** cùng số hiệu: văn bản soạn thảo, Unicode sạch, rút chữ dùng ngay. Hai PDF đã tải về bị xóa — nặng 12 MB và không đọc được.

Đây là lý do `source_doc` của nhóm `phap_ly` trỏ tới `.md` và `page` là `null`.

## Đổi căn cứ pháp lý — 23/08/2026

Bốn điều khoản `phap_ly` trước đây trỏ vào văn bản **đã hết hiệu lực**: TT 23/2014/TT-NHNN Điều 15a (hết hiệu lực 01/07/2024) và NĐ 13/2023/NĐ-CP (hết hiệu lực 01/01/2026). Lý do đầy đủ và vì sao giữ nguyên `clause_code`: khối chú thích đầu [`../policies.yaml`](../policies.yaml).

Hai điểm đáng nhớ:

- **Ba mốc 60 ngày / 30 ngày làm việc / 05 ngày làm việc không đổi** giữa văn bản cũ và mới, nên câu chữ nói với khách giữ nguyên. Chỉ căn cứ đổi.
- Điều 6 của văn bản mới áp cho **tổ chức cung ứng dịch vụ trung gian thanh toán** — đúng loại hình ví điện tử. TT 23/2014 vốn chỉ dành cho tài khoản thanh toán tại ngân hàng, nên căn cứ cũ không chỉ hết hiệu lực mà còn không đúng loại hình.

## Quy ước cho mọi văn bản trong thư mục này

1. **Mỗi điều khoản nội bộ có đúng một `clause_code`**, ghi ngay dưới tiêu đề điều bằng dòng `**Mã tra cứu:** ...`.
2. **`anchor_text` là dòng tiêu đề điều** — `## Điều 3. …` với văn bản nội bộ, `Điều 6. …` với văn bản QPPL. Phải **duy nhất** trong phạm vi tệp. **Đổi tiêu đề = đổi anchor**, cập nhật `policies.yaml` cùng lúc.
3. **Mục "Nội dung thông báo cho khách hàng"** trong văn bản nội bộ phải khớp `citation_customer` của registry — cổng kiểm so từng ký tự.
4. **Điều kiện áp dụng** phải khớp `when` của rule tương ứng trong bản `workflow_version` đang `ACTIVE`.
5. **Không sửa tay tệp trong `phap_ly/`** — chúng là bản sao nguyên văn, dựng lại bằng `scripts/fetch_policy_docs.py`.

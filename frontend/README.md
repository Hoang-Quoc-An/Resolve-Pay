# Giao diện ResolvePay

Giao diện web cho quy trình xử lý khiếu nại giao dịch, gồm hai cổng tách biệt.

Chạy trên [`vinext`](https://www.npmjs.com/package/vinext) — một runtime App Router biên dịch sang Cloudflare Workers. Không phải Next.js chuẩn, nên **không deploy được lên Vercel**.

## Cấu trúc route

```
app/
  page.tsx                      Trang chủ khách hàng
  xac-thuc/                     Xác thực OTP
  khieu-nai/                    Form khiếu nại ba bước
  theo-doi/                     Tra cứu theo mã yêu cầu
  theo-doi/[ticketId]/          Tiến trình xử lý và kết quả
  nhan-vien/dang-nhap/          Đăng nhập cổng kiểm soát
  nhan-vien/                    Hàng chờ phê duyệt theo cấp
  nhan-vien/ho-so/[proposalId]/ Hồ sơ quyết định
  nhan-vien/xem-xet-thu-cong/   Hồ sơ cần xử lý trực tiếp
  nhan-vien/audit/              Audit trail
  nhan-vien/chay-thu/           Chạy thử điều tra (nội bộ, ẩn sau cờ)
  not-found.tsx  error.tsx      Trang 404 và ranh giới lỗi
```

Màn hình nghiệp vụ nằm trong `app/features/`, thành phần dùng chung trong `app/components/`.

## Quy ước

**`lib/api.ts` là seam duy nhất nối tới backend.** Không component nào gọi `fetch` trực tiếp. Mã lỗi backend được dịch sang câu tiếng Việt tại đây, một chỗ.

**Không tự viết lại câu chữ trạng thái cho khách hàng.** Backend trả `state_label`; giao diện hiển thị nguyên văn. Quy tắc này được kiểm bằng test phủ định — cụm "đã hoàn tiền" chỉ được xuất hiện khi giao dịch thực sự đã thực thi.

**Không dùng màu để mang thông tin sống còn.** Mức rủi ro, hạn SLA và cấp thẩm quyền luôn hiển thị bằng chữ và số; màu chỉ hỗ trợ.

**Nạp dữ liệu qua `useAsyncData`** trong `lib/hooks.ts`, không tự viết effect gọi API trong từng màn hình.

## Chạy local

```bash
npm install
npm run dev
```

Mở `http://localhost:3000`. Backend cần chạy sẵn tại `http://localhost:8000`; chạy cả hai bằng `make demo` ở thư mục gốc.

## Cấu hình

Sao chép `.env.example` thành `.env.local`.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Địa chỉ backend |
| `NEXT_PUBLIC_DEMO_HINTS` | `false` | Hiện tài khoản dùng thử trên màn đăng nhập |
| `NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE` | `false` | Mở màn chạy thử điều tra S10 |

Biến `NEXT_PUBLIC_*` được **nhúng vào bundle lúc build**. Đổi địa chỉ backend thì phải build lại, không sửa được lúc chạy.

Màn S10 cần bật cờ ở **cả hai phía**: `NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE` cho giao diện và `ENABLE_DEBUG_INVESTIGATE` cho backend. Cả hai luôn tắt ở môi trường thật.

## Kiểm tra trước khi gửi PR

```bash
npm run lint
npm run typecheck
npm run test
npm run build
```

Hoặc `make frontend-check` ở thư mục gốc.

## Test

Vitest + Testing Library, đặt trong `tests/`. Bộ test tập trung vào những chỗ sai sẽ gây hậu quả thật:

- **Câu chữ cho khách hàng** — không trạng thái nào trước `EXECUTED` được nói "đã hoàn tiền"; mã trạng thái kỹ thuật không lọt ra giao diện.
- **Thẩm quyền phê duyệt** — cấp thấp bị chặn thao tác trên hồ sơ vượt cấp; hồ sơ đã có quyết định bị khóa.
- **Ghi chú bắt buộc** — không mở hộp xác nhận khi thiếu căn cứ giải trình.
- **Ánh xạ lỗi API** — mã lỗi backend ra đúng câu tiếng Việt, giữ `status` để nơi gọi phân nhánh.
- **Phiên đăng nhập** — token hết hạn bị bỏ, dữ liệu hỏng không làm vỡ giao diện.

## Giao diện tối

Bảng màu định nghĩa bằng token CSS trong `app/globals.css`. Chế độ tối chỉ trỏ lại cùng bộ token dưới `prefers-color-scheme: dark`, nên mỗi thành phần chỉ có một định nghĩa màu.

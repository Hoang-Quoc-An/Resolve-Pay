# Triển khai, cấu hình và CI

## Chạy local bằng Docker

```bash
docker compose up --build -d
```

Mở `http://localhost:3000`; backend ở `http://localhost:8000/health`. Compose tạo PostgreSQL, backend và frontend; backend tự seed ở cấu hình Docker mặc định. Dừng bằng `docker compose down`. Chỉ dùng `-v` khi chủ động xóa dữ liệu PostgreSQL local.

Khi chỉ sửa frontend, rebuild/recreate riêng service frontend:

```bash
docker compose up -d --build frontend
```

Đổi `NEXT_PUBLIC_API_URL` hoặc các biến `NEXT_PUBLIC_*` cần rebuild frontend vì chúng được nhúng lúc build. Đổi API key LLM/backend env thì recreate backend là đủ:

```bash
docker compose up -d --force-recreate backend
```

## Cấu hình tối thiểu

Sao chép `.env.example` thành `.env`. Local Docker chạy được bằng các giá trị mặc định; điền ít nhất một trong `MISTRAL_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` nếu muốn dùng LLM thật. Local bỏ qua provider không có key; nếu tất cả provider không khả dụng, trợ lý vẫn chạy fallback mô phỏng/static RAG.

| Tầng | API key | Model bắt buộc cho production v2+ |
|---|---|---|
| 1 | `MISTRAL_API_KEY` | `MISTRAL_MODEL=mistral-small-2603` |
| 2 | `OPENAI_API_KEY` | `OPENAI_MODEL=gpt-5.6-terra` |
| 3 | `GEMINI_API_KEY` | `GEMINI_MODEL=gemini-2.5-flash` |

Deploy version `2.x.x` chỉ tiếp tục khi `.env.production` có đủ ba API key không rỗng và ba model khớp chính xác bảng trên. Không khai báo `GROQ_API_KEY` hoặc `whisper-large-v3-turbo`; chúng không còn thuộc cấu hình hệ thống.

Production phải đặt giá trị riêng cho `AUTH_SECRET_KEY`, `STAFF_PORTAL_PASSCODE`, URL database và CORS. Không bật `PUBLIC_DEMO_HINTS`, `ENABLE_DEBUG_INVESTIGATE`, `ENABLE_FAULT_INJECTION` ngoài demo/test.

## CI hiện hành

GitHub Actions chạy trên `main`/`develop` và pull request:

- Backend: Ruff, format, mypy, pytest + coverage tối thiểu 80%.
- PostgreSQL compatibility: seed/schema và test durability trên PostgreSQL 16.
- Frontend: `npm ci`, lint, typecheck, Vitest, production build.
- E2E smoke: luồng HTTP thật.
- Docker: build backend/frontend và kiểm health/route.
- Dependency audit: cảnh báo, hiện `continue-on-error` để không che kết quả kiểm thử chính.

File workflow là `.github/workflows/ci.yml`; release/deploy là quy trình riêng. Đọc `README.md` cho lệnh demo và tài khoản mẫu.

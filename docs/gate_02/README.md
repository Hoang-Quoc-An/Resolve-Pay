# Gate 2 Deliverables & Submission Overview — ResolvePay

Tài liệu này tổng hợp toàn bộ hồ sơ báo cáo và minh chứng nghiệm thu cho **Gate 2 (MVP Phase)** của dự án **ResolvePay — Trung tâm xử lý khiếu nại giao dịch ví điện tử**.

---

##  Danh mục Deliverables & Trạng thái nghiệm thu

| STT | Deliverables Yêu cầu | Trạng thái | Nơi lưu trữ / Minh chứng |
|:---:|---|:---:|---|
| **1** | **MVP Demo Video** (3 phút show user flow end-to-end) | Hoàn thành | [Xem Video Demo](https://youtu.be/B7nZER4MGLo) · Chi tiết kịch bản trong [`presentation/README.md`](../../presentation/README.md) |
| **2** | **Architecture diagram** (Sơ đồ thành phần & Data flow) |  Hoàn thành | Sơ đồ chi tiết tại [`docs/gate_02/architecture.md`](architecture.md) & [`ARCHITECTURE.md`](../../ARCHITECTURE.md) |
| **3** | **Git Repo merged PRs** (≥ 10 PRs merged) |  Hoàn thành | **15 Pull Requests đã merged** (PR #1 đến PR #19) trên main repository |
| **4** | **README.md** (Setup, env vars, sample queries, ...) |  Hoàn thành | Gốc tại [`README.md`](../../README.md) và bản tổng hợp ở dưới |
| **5** | **Evaluation Evidences** (≥ 5 manual test cases) |  Hoàn thành | File minh chứng thực tế [`docs/gate_02/eval_evidence.md`](eval_evidence.md) |

---

##  Demo Video Link

- **Link Video Demo (YouTube/Loom):** [ResolvePay Gate 2 Demo Video](https://youtu.be/B7nZER4MGLo)
- **Kịch bản quay:** Show toàn bộ luồng End-to-End từ Khách hàng gửi khiếu nại $\rightarrow$ AI Agent tự động điều tra dữ liệu $\rightarrow$ Nhân viên kiểm duyệt phê duyệt HITL $\rightarrow$ Thực thi hoàn tiền & Audit Trail.

---

##  Hướng dẫn cài đặt & Chạy ứng dụng (Setup Instructions)

### Chạy nhanh bằng Docker (Khuyên dùng)

```bash
# Khởi động toàn bộ Stack (PostgreSQL, FastAPI Backend, Next.js Frontend)
docker compose up --build -d
```
Ứng dụng khả dụng tại:
- **Cổng Khách hàng:** `http://localhost:3000`
- **Cổng Kiểm soát:** `http://localhost:3000/nhan-vien/dang-nhap`
- **API Documentation:** `http://localhost:8000/docs`

### Chạy trên máy cục bộ (Local Development)

```bash
make install    # Tạo .venv và cài đặt dependencies
make demo       # Khởi chạy ứng dụng và nạp dữ liệu mẫu
```

---

##  Biến môi trường (Environment Variables)

Toàn bộ biến cấu hình được khai báo trong [`src/config.py`](../../src/config.py) và mẫu [`env.example`](../../.env.example):

### 1. Backend API & Core System (`src/config.py`)

| Biến môi trường | Bắt buộc | Mặc định (Local) | Mô tả chi tiết |
|---|:---:|---|---|
| `DATABASE_URL` | **Có** | `sqlite:///./data/app.db` | PostgreSQL URL cho production hoặc SQLite cho local. |
| `APP_ENV` | Không | `development` | Môi trường: `development`, `test`, hoặc `production`. |
| `APP_PORT` | Không | `8000` | Cổng HTTP lắng nghe của FastAPI backend. |
| `CORS_ORIGINS` | Không | `http://localhost:3000` | Danh sách origin giao diện được cấp phép, phân tách bằng dấu phẩy. |
| `AUTH_SECRET_KEY` | **Production** | `p240-demo-auth-session` | Khóa mã hóa ký JWT Session. *(APP_ENV=production mà để mặc định sẽ từ chối khởi động)*. |
| `STAFF_PORTAL_PASSCODE` | **Production** | `resolvepay-demo` | Mật khẩu truy cập cổng kiểm soát nhân viên. *(Bắt buộc đổi ở production)*. |
| `OPENAI_API_KEY` | Khi dùng LLM | `sk-...` | API Key OpenAI gọi `gpt-4o-mini`. |
| `MODEL_NAME` | Không | `gpt-4o-mini` | Tên mô hình LLM tương thích OpenAI / LangChain. |
| `LLM_TEMPERATURE` | Không | `0.7` | Độ sáng tạo của mô hình LLM (0.0 đến 2.0). |
| `DATABASE_SEED_ON_STARTUP` | Không | `false` | Tự động nạp dữ liệu seed khi backend khởi tạo (dùng cho demo/local). |
| `ENABLE_DEBUG_INVESTIGATE` | Không | `false` | Bật/tắt endpoint chạy thử điều tra S10 (luôn `false` trên môi trường thật). |
| `CHROMA_PERSIST_DIR` | Không | `./data/chroma` | Thư mục lưu trữ vector database. |

### 2. Frontend & Docker Environment (`docker-compose.yml`)

| Biến môi trường | Mặc định | Mô tả chi tiết |
|---|---|---|
| `PUBLIC_API_URL` | `http://localhost:8000` | Địa chỉ REST API backend để trình duyệt kết nối đến. |
| `PUBLIC_DEMO_HINTS` | `true` | Hiển thị thẻ gợi ý tài khoản/mật khẩu demo trên giao diện UI (luôn `false` ở production). |
| `FRONTEND_PORT` | `3000` | Cổng công khai của web ứng dụng. |
| `POSTGRES_PASSWORD` | `ai20k-local` | Mật khẩu PostgreSQL container trong docker-compose. |

---

##  Sample API Queries (cURL mẫu)

### 1. Khách hàng xác thực OTP và lấy Token
```bash
curl -X POST http://localhost:8000/auth/verify \
  -H "Content-Type: application/json" \
  -d '{"phone": "0901234567", "otp": "482910"}'
```

### 2. Gửi khiếu nại giao dịch bị trừ tiền hai lần
```bash
curl -X POST http://localhost:8000/complaints \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <CUSTOMER_TOKEN>" \
  -d '{"tx_id": "GD-3003", "reason": "tru_tien_hai_lan"}'
```

### 3. Tra cứu kết quả điều tra của AI Engine
```bash
curl -X GET http://localhost:8000/tickets/TCK-G2-GD-3003 \
  -H "Authorization: Bearer <CUSTOMER_TOKEN>"
```

### 4. Nhân viên đăng nhập cổng kiểm soát
```bash
curl -X POST http://localhost:8000/auth/staff/login \
  -H "Content-Type: application/json" \
  -d '{"staff_id": "nv_103", "passcode": "resolvepay-demo"}'
```

### 5. Phê duyệt đề xuất hoàn tiền (Human-In-The-Loop)
```bash
curl -X POST http://localhost:8000/proposals/RP-717A2A/approve \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <STAFF_TOKEN>" \
  -d '{"action": "APPROVE", "note": "Xác nhận lỗi hệ thống trừ trùng giao dịch GD-3004"}'
```

---

##  Danh sách Pull Requests Merged (≥ 10 PRs)

Hệ thống đã trải qua **15 PRs merged** đạt chuẩn kiểm thử:
- `PR #1`: Feature R3 Base Integration
- `PR #4`: Feature Huu-Khanh Base Setup
- `PR #6`: DB Schema & Migrations
- `PR #7`: Seed Data Fixtures & Business Rules
- `PR #8`: DB Access Layer & Transaction Repositories
- `PR #10`: Status History & Audit Trail Tools
- `PR #11`: Role 3 HITL Approval Engine
- `PR #12`: Core Engine LangGraph Decision Graph
- `PR #13`: Role 4 Audit Trail & Policy Registry
- `PR #14`: Duplicate Detection Engine & Windowing Rules
- `PR #15`: Core Engine Refactoring & Guardrails
- `PR #16`: Partner Bank Fraud Check Mock Tools
- `PR #17`: Transactions API & Security Controls
- `PR #18`: NV2 G2 Flow Integration
- `PR #19`: Decision Engine & Matrix Unit Tests

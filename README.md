# ResolvePay — Trung tâm Tiếp nhận & Xử lý Khiếu nại Giao dịch Tự động bằng AI Agent
### *AI-Powered Transaction Dispute Resolution Center for Digital Wallets*

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_AI-FF6F00?style=for-the-badge&logo=langchain&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![Next.js](https://img.shields.io/badge/Next.js-15_(React_19)-000000?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector_RAG-FF4F00?style=for-the-badge)](https://www.trychroma.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![Test Coverage](https://img.shields.io/badge/Coverage-≥80%25-brightgreen?style=for-the-badge&logo=pytest)](https://docs.pytest.org/)

---

## 📌 Giới thiệu Tổng quan (Overview)

**ResolvePay Dispute Resolution Center** là hệ thống AI Agent thế hệ mới chuyên tiếp nhận, điều tra và điều phối xử lý khiếu nại giao dịch cho ví điện tử. Hệ thống kết hợp sức mạnh của **Mô hình ngôn ngữ lớn (LLM)**, **Agentic Workflow (LangGraph)**, **Vector RAG (ChromaDB)** và **Kiểm soát viên người thật (Human-In-The-Loop - HITL)** để rút ngắn thời gian xử lý tranh chấp từ vài ngày xuống còn vài phút nhưng vẫn đảm bảo an toàn tài chính tuyệt đối.

> 🔒 **Ranh giới Tin cậy Cốt lõi (Core Trust Boundary):**
> * **Điều tra & Phân loại:** Tự động hóa 100%, hoạt động ở chế độ **Chỉ-đọc (Read-Only)** trên dữ liệu gốc.
> * **Hoàn tiền & Quyết định tài chính:** Có-ghi (Write-enabled), **bắt buộc dừng lại chờ Kiểm soát viên phê duyệt (Human-in-the-Loop)** theo ma trận phân quyền.
> * **Không có bất kỳ đường dẫn nào trong đồ thị Agent đi thẳng từ Đề xuất AI tới Thực thi chi trả tiền.**

---

## 🌟 Tính năng Nổi bật (Key Highlights)

### 1. 🏛️ Cơ chế Tiếp nhận Hai Cửa ngõ (Dual-Entry Intake)
* **Cửa ngõ 1 — Form Khiếu nại Chuẩn hóa (`/khieu-nai`):** Giao diện 1 chạm, chọn giao dịch từ lịch sử ví, chọn lý do từ danh mục có sẵn và tạo Ticket tức thì.
* **Cửa ngõ 2 — Trợ lý AI Chatbot & NLU (`/chat`, `/tro-ly`):**
  * Đọc hiểu văn bản tự nhiên, bóc tách cấu trúc bằng Pydantic Structured Output: `{category, reason_code, confidence, extracted_facts}`.
  * Tích hợp **Policy RAG** giải đáp chính sách (Thông tư 23/NHNN & SOP nội bộ) theo thời gian thực.
  * Tương tác hỏi lại và chỉ tạo Ticket khi khách hàng xác nhận đồng ý (`ADR-007`).

### 2. 🧠 Động cơ Điều tra AI Đa tác tử (LangGraph StateGraph)
* 5 Công cụ điều tra chuyên biệt ở tầng dữ liệu (Read-Only Tools):
  1. `get_transaction_status`: Kiểm tra trạng thái tức thời của giao dịch.
  2. `get_transaction_history`: Phân tích lịch sử dòng tiền ví người dùng.
  3. `check_duplicate_transaction`: Quét trùng lặp giao dịch trong cửa sổ thời gian.
  4. `check_partner_bank_status`: Kiểm tra trạng thái đối soát từ ngân hàng đối tác.
  5. `check_fraud_signal`: Đánh giá tín hiệu rủi ro, gian lận và lịch sử khiếu nại.
* **Multi-Provider LLM Fallback:** Hỗ trợ cơ chế tự động chuyển vùng dự phòng: `Mistral Small 4` ➔ `GPT-5.6 Terra` ➔ `Gemini 2.5 Flash`.

### 3. 👥 Quy trình Phê duyệt HITL 4 Cấp Phân quyền (Tiered Approvals)
* Ma trận định tuyến thẩm quyền phê duyệt dựa trên số tiền bồi hoàn, điểm rủi ro và cờ gian lận:
  * **Cấp L1:** Giá trị $< 1.000.000$ VNĐ.
  * **Cấp L2:** Giá trị $< 5.000.000$ VNĐ.
  * **Cấp L3:** Giá trị $< 20.000.000$ VNĐ.
  * **Cấp L4:** Giá trị $\ge 20.000.000$ VNĐ — Yêu cầu **Duyệt kép (Dual Approval)** và bảo vệ chống xung đột bằng `RLock`.
* Cơ chế **Tái kiểm Snapshot (`txn_snapshot`)** và **Idempotency Key**: Nếu trạng thái giao dịch biến động giữa lúc AI đề xuất và lúc phê duyệt, lệnh chi trả bị hủy ngay lập tức để bảo vệ tài sản.

### 4. 🛡️ Bộ 5 Lớp Guardrails Toàn diện (5-Layer Safety Stack)
```
[Khách tương tác] ➔ 🛡️ G4: Owner/PDPA Guard ➔ 🛡️ G3: Fact Guard ➔ 🛡️ G1: Truth Guard ➔ 🛡️ G2: HITL Guard ➔ 🛡️ G5: Immutable Audit
```
* **G1 (Truth Guard):** Không bao giờ phát ngôn *"Đã hoàn tiền"* khi giao dịch chưa thực sự chuyển sang trạng thái `EXECUTED`.
* **G2 (Mandatory HITL Guard):** Không tồn tại cạnh nối trực tiếp từ node AI Lập đề xuất đến node Thực thi.
* **G3 (Fact Guard):** 100% số liệu tiền và mã giao dịch được trích xuất từ Database thô, 0% AI bịa số liệu.
* **G4 (Owner & PDPA Guard):** Kiểm soát phân quyền chủ sở hữu tài khoản và tự động băm SHA-256 thông tin nhạy cảm.
* **G5 (Append-Only Audit Log):** Mọi hành động, câu hỏi, phản hồi và quyết định đều được ghi vết bất biến vào `activity_log`.

### 5. 🛑 Cơ chế Chống Spam & Giới hạn Tần suất (Anti-Spam & Rate Limiting)
* **Velocity Threshold Control:** Giới hạn số lượng khiếu nại trong 24 giờ / 30 ngày.
* **Chat Input Lock & Context Sliding Window (`ADR-008`):** Tự động khóa ô chat khi ticket đang chờ duyệt (`PENDING_APPROVAL`) hoặc chờ đối soát (`AWAITING_PARTNER`), giới hạn 10 tin nhắn gần nhất để tránh cạn kiệt token.
* **API Rate Limiting:** Bảo vệ hạ tầng khỏi các đợt tấn công từ chối dịch vụ.

---

## 📐 Kiến trúc Hệ thống (System Architecture)

```mermaid
graph TB
    subgraph Client["Trình duyệt (Frontends)"]
        CUS["Cổng Khách hàng<br/>/, /khieu-nai, /theo-doi, /chat"]
        STAFF["Cổng Kiểm soát<br/>/nhan-vien/*"]
    end

    subgraph Edge["Frontend Runtime (Next.js / Cloudflare Workers)"]
        UI["vinext · App Router<br/>React 19, Client State & API Seam"]
    end

    subgraph API["FastAPI Backend (Python 3.11+)"]
        AUTH["Auth Module<br/>Khách OTP · Nhân viên Session"]
        INTAKE["Intake & NLU<br/>/complaints, /nlu, /chat"]
        ENGINE["Investigation Engine<br/>/tickets"]
        APPROVAL["HITL Approval Engine<br/>/proposals, /approval-queue"]
        RAG_SRV["Policy RAG & Audit<br/>/policies, /audit"]
    end

    subgraph Agent["LangGraph StateGraph Engine"]
        GRAPH["Node Phân loại & Ra quyết định"]
        TOOLS["5 Tool Điều tra (Read-Only)"]
    end

    subgraph Storage["Cơ sở Dữ liệu & Lưu trữ Vector"]
        CHROMA[("ChromaDB Vector Store<br/>Policy Docs Embeddings")]
        DB[("PostgreSQL 16 / SQLite<br/>Customers, Accounts, Transactions<br/>Tickets, Proposals, Activity Logs")]
    end

    CUS --> UI
    STAFF --> UI
    UI -->|REST HTTPS| AUTH & INTAKE & ENGINE & APPROVAL & RAG_SRV
    ENGINE --> GRAPH --> TOOLS
    TOOLS -->|Chỉ-đọc| DB
    RAG_SRV --> CHROMA
    INTAKE & APPROVAL --> DB
    APPROVAL -.->|Ghi tiền sau khi duyệt| DB
```

---

## 🚪 Hai Cổng Sản phẩm & Tài khoản Thử nghiệm (Portals & Accounts)

| Cổng | Đường dẫn | Đối tượng | Chức năng chính |
|---|---|---|---|
| **Cổng Khách hàng** | `/`, `/xac-thuc`, `/khieu-nai`, `/theo-doi`, `/chat` | Chủ ví ResolvePay | Gửi khiếu nại, chat trợ lý AI, tra cứu chính sách, theo dõi trạng thái ticket thời gian thực, yêu cầu xem xét lại. |
| **Cổng Kiểm soát** | `/nhan-vien/*` | Chuyên viên & Quản lý | Xem danh sách ticket, hàng chờ phê duyệt L1-L4, thẩm định hồ sơ AI, xem xét thủ công, kiểm toán vết hệ thống (Audit trail). |

### 🔑 Thông tin Đăng nhập Mẫu (Demo Credentials)

| Vai trò | Đường dẫn đăng nhập | Tài khoản (Phone / Staff ID) | Mật khẩu / OTP | Quyền hạn |
|---|---|---|---|---|
| **Khách hàng** | `/xac-thuc` | `0901234567` | `482910` | Tạo và theo dõi khiếu nại cá nhân |
| **Nhân viên L1** | `/nhan-vien/dang-nhap` | `nv_101` | `resolvepay-demo` | Phê duyệt hoàn tiền $< 1.000.000$ VNĐ |
| **Nhân viên L2** | `/nhan-vien/dang-nhap` | `nv_102` | `resolvepay-demo` | Phê duyệt hoàn tiền $< 5.000.000$ VNĐ |
| **Nhân viên L3** | `/nhan-vien/dang-nhap` | `nv_103` | `resolvepay-demo` | Phê duyệt hoàn tiền $< 20.000.000$ VNĐ |
| **Nhân viên L4** | `/nhan-vien/dang-nhap` | `nv_104` | `resolvepay-demo` | Phê duyệt cấp cao $\ge 20.000.000$ VNĐ & Xem Audit Trail |
| **An ninh (Security)** | `/nhan-vien/dang-nhap` | `nv_sec` | `resolvepay-demo` | Điều tra và xử lý hồ sơ nghi vấn gian lận |

---

## ⚡ Hướng dẫn Khởi chạy Nhanh (Quickstart Guide)

### Cách 1: Chạy bằng Docker Compose (Khuyên dùng - Không cần cài Python/Node)

```bash
# 1. Khởi động toàn bộ stack (PostgreSQL, Backend API, Frontend UI)
docker compose up --build -d

# 2. Truy cập hệ thống
# Cổng Khách hàng: http://localhost:3000
# Cổng Kiểm soát:  http://localhost:3000/nhan-vien
# API Swagger Docs: http://localhost:8000/docs
```

#### Nạp dữ liệu Demo 6 Kịch bản Thực tế:
```bash
make demo-data
```
Lệnh trên sẽ gửi request qua chính REST API thật để tạo 6 hồ sơ bao phủ toàn bộ các nhánh rẽ nghiệp vụ:

| Mã GD | Loại khiếu nại | Trạng thái kết thúc | Ý nghĩa kịch bản |
|---|---|---|---|
| `GD-3003` | Trừ tiền 2 lần | `EXECUTED` | Toàn tuyến thành công: Điều tra ➔ Duyệt L3 ➔ Hoàn tiền ngay |
| `GD-1101` | Trừ tiền 2 lần (Số tiền lớn) | `PENDING_APPROVAL` | Dừng ở hàng chờ L4, thử nghiệm cơ chế chặn vượt cấp |
| `GD-4001` | Hoàn học phí quá hạn | `REJECTED` | Từ chối theo quy định đối tác, hỗ trợ khiếu nại lại |
| `GD-2002` | Nạp tiền chưa vào ví | `AWAITING_PARTNER` | Đang đối soát với ngân hàng đối tác (SLA 30 ngày) |
| `GD-6006` | Chuyển nhầm người nhận | `NO_ACTION_NEEDED` | Trả lời tự động, trích dẫn Điều 15 Thông tư 23/NHNN |
| `GD-7007` | Giao dịch bất thường khác | `PENDING_HUMAN_REVIEW` | Rẽ vào màn hình xem xét thủ công S8 |

Để dừng stack: `docker compose down -v`

---

### Cách 2: Chạy Local Development

#### Yêu cầu môi trường:
* Python 3.11+
* Node.js 20+ hoặc 22+
* Make

```bash
# 1. Cài đặt toàn bộ dependencies (tạo .venv và npm install)
make install

# 2. Chuẩn bị file môi trường
cp .env.example .env

# 3. Chạy kiểm tra môi trường và khởi động song song Backend + Frontend
make demo
```

---

## 📡 Các Câu Lệnh cURL Thao Tác API Mẫu (Sample cURL)

```bash
# 1. Khách hàng xác thực OTP nhận Access Token
curl -X POST http://localhost:8000/auth/verify \
  -H "Content-Type: application/json" \
  -d '{"phone": "0901234567", "otp": "482910"}'

# 2. Khách hàng gửi khiếu nại giao dịch
curl -X POST http://localhost:8000/complaints \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <CUSTOMER_TOKEN>" \
  -d '{"tx_id": "GD-3003", "reason": "tru_tien_hai_lan"}'

# 3. Tra cứu tiến trình xử lý Ticket & Đề xuất của AI Engine
curl -X GET http://localhost:8000/tickets/TCK-G2-GD-3003 \
  -H "Authorization: Bearer <CUSTOMER_TOKEN>"

# 4. Nhân viên đăng nhập Cổng kiểm soát (Cấp L3)
curl -X POST http://localhost:8000/auth/staff/login \
  -H "Content-Type: application/json" \
  -d '{"staff_id": "nv_103", "passcode": "resolvepay-demo"}'

# 5. Nhân viên duyệt đề xuất hoàn tiền (HITL)
curl -X POST http://localhost:8000/proposals/RP-717A2A/approve \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <STAFF_TOKEN>" \
  -d '{"action": "APPROVE", "note": "Đã xác minh lỗi kỹ thuật hệ thống trừ tiền trùng"}'
```

---

## 🧪 Kiểm thử & Đánh giá Chất lượng AI (Testing & Eval)

Hệ thống áp dụng **Kiến trúc Đánh giá 2 Tầng (2-Tier Eval Architecture)**:

```
┌────────────────────────────────────────────────────────┐
│ TẦNG 1: Deterministic Test (CI/CD Quality Gate)        │ ➔ 239 backend test, 65 frontend test, 16-step smoke
│ (Tốc độ mili-giây, tốn 0đ API, chạy tự động mỗi PR)   │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│ TẦNG 2: AI-Assisted Eval (RAGAS + LLM-as-a-Judge)      │ ➔ Đo lường Faithfulness, Context Recall, Factuality
│ (Chạy định kỳ trên tập Corpus vàng dán nhãn tay)       │
└────────────────────────────────────────────────────────┘
```

```bash
# Chạy toàn bộ cổng kiểm tra backend (Lint, Typecheck, 239 Unit/Integration Tests)
make check

# Chạy kiểm tra Frontend (Lint, Typecheck, Vitest, Next.js Build)
make frontend-check

# Chạy E2E Smoke Test 16 bước kịch bản nghiệp vụ qua HTTP thật
make smoke

# Chạy đánh giá Corpus NLU (126 ca test nhãn tay - Yêu cầu Accuracy ≥ 85%)
make corpus-nlu
```

---

## ⚙️ Cấu hình Môi trường (Environment Variables)

| Biến môi trường | Bắt buộc | Mặc định | Mô tả chi tiết |
|---|:---:|---|---|
| `DATABASE_URL` | Có | `sqlite:///./data/app.db` | Đường dẫn kết nối CSDL (SQLite cho local, PostgreSQL cho Production) |
| `APP_ENV` | Không | `development` | Môi trường thực thi: `development`, `test`, `production` |
| `AUTH_SECRET_KEY` | Ở Prod | `resolvepay-secret-key-...` | Khóa bí mật ký mã hóa JWT token session |
| `STAFF_PORTAL_PASSCODE` | Ở Prod | `resolvepay-demo` | Mật khẩu truy cập Cổng nhân viên |
| `MISTRAL_API_KEY` | 1 trong 3 | - | API Key cho Mistral AI (Model chính: Mistral Small 4) |
| `OPENAI_API_KEY` | Không | - | API Key cho OpenAI (Fallback 1: `gpt-5.6-terra`) |
| `GEMINI_API_KEY` | Không | - | API Key cho Google Gemini (Fallback 2: `gemini-2.5-flash`) |
| `CHROMA_PERSIST_DIR` | Không | `./data/chroma_db` | Thư mục lưu trữ vector embeddings của ChromaDB |
| `NEXT_PUBLIC_API_URL` | Không | `http://localhost:8000` | Địa chỉ backend API cho Next.js giao diện |

---

## 📂 Cấu trúc Thư mục Dự án (Project Structure)

```
├── .github/workflows/       # CI/CD Pipeline (Backend check, Frontend check, PostgreSQL test)
├── data/                    # CSDL SQLite, Vector DB ChromaDB & Policy Docs Markdown
│   ├── corpus/              # Corpus dán nhãn tay phục vụ Benchmark & NLU Eval
│   └── policy_docs/         # Tài liệu Thông tư 23/NHNN và SOP nội bộ
├── docs/                    # Tài liệu đặc tả hệ thống toàn diện
│   ├── 01-nen-tang/         # Phạm vi, kiến trúc tổng quan và guardrails
│   ├── 02-nghiep-vu/        # Luồng ticket, phê duyệt, ma trận chính sách
│   ├── 03-ky-thuat/         # Tech stack, API specs, RBAC, AI/RAG, Docker & CI
│   └── 04-kiem-thu/         # Kế hoạch nghiệm thu, chiến lược kiểm thử
├── frontend/                # Ứng dụng Next.js 15 (React 19, TypeScript)
│   ├── app/                 # App Router (Cổng khách hàng + Cổng kiểm soát)
│   ├── features/            # Feature modules (tracking, approvals, assistant, wallet)
│   └── lib/                 # API Seam client & Session Store
├── scripts/                 # Scripts tự động hóa, seed demo data, index RAG
├── src/                     # Mã nguồn Backend FastAPI
│   ├── agents/              # LangGraph Agent StateGraph, Nodes & 5 Read-Only Tools
│   ├── api/                 # FastAPI Route Handlers (Auth, Complaints, Tickets, Proposals...)
│   ├── middleware/          # RBAC Authentication & PDPA Data Filter
│   ├── models/              # SQLAlchemy Database Models & Pydantic Schemas
│   └── services/            # Business Logic, Approval Engine, RAG, NLU, Ledger
├── Dockerfile               # Dockerfile multi-stage backend
├── docker-compose.yml       # Cấu hình triển khai full-stack Docker Compose
├── Makefile                 # Toàn bộ phím tắt điều khiển dự án
├── ARCHITECTURE.md          # Chi tiết thiết kế kiến trúc kỹ thuật
├── master_plan.md           # Kế hoạch phát triển & tiêu chuẩn nghiệm thu
└── README.md                # Tài liệu tổng quan dự án
```

---

## 📚 Tài liệu Nghiên cứu & Tham khảo Thêm

* 📖 [Kiến trúc Kỹ thuật Chi tiết (`ARCHITECTURE.md`)](ARCHITECTURE.md)
* 📋 [Kế hoạch & Báo cáo Tiến độ Nghiệm thu (`master_plan.md`)](master_plan.md)
* 📝 [Nhật ký Cập nhật Phiên bản (`CHANGELOG.md`)](CHANGELOG.md)
* 📑 [Thư mục Tài liệu Đặc tả Nghiệp vụ & Kỹ thuật (`docs/`)](docs/)

---

## 📄 Bản quyền (License)

Dự án được xây dựng và phát hành theo giấy phép mã nguồn mở [MIT License](LICENSE).
Mọi thắc mắc và đóng góp xin vui lòng mở Issue hoặc Pull Request trên GitHub.

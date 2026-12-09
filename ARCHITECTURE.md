# Kiến trúc hệ thống

## Tổng quan

Hệ thống chia luồng xử lý khiếu nại thành hai nửa có mức rủi ro khác nhau, ngăn cách bằng một ranh giới tin cậy rõ ràng. Nửa **điều tra** chỉ đọc dữ liệu và chạy tự động hoàn toàn; nửa **quyết định tài chính** có ghi và luôn dừng chờ người duyệt. Mọi kết luận đều truy được về bản ghi hệ thống, và mọi thao tác đều để lại vết append-only.

Ranh giới này được bảo đảm ở **tầng luồng**, không ở tầng lời nhắc: đồ thị agent không có cạnh nào nối từ bước lập đề xuất tới bước thực thi.

## Sơ đồ thành phần

```mermaid
graph TB
    subgraph Client["Trình duyệt"]
        CUS["Cổng khách hàng<br/>/, /khieu-nai, /theo-doi"]
        STAFF["Cổng kiểm soát<br/>/nhan-vien/*"]
    end

    subgraph Edge["Cloudflare Workers"]
        UI["vinext · App Router<br/>render + phục vụ tĩnh"]
    end

    subgraph API["FastAPI · Render"]
        AUTH["Auth<br/>OTP khách · session nhân viên"]
        INTAKE["Tiếp nhận<br/>/complaints"]
        ENGINE["Điều phối điều tra<br/>/tickets"]
        APPROVAL["Phê duyệt HITL<br/>/proposals, /approval-queue"]
        POLICY["Chính sách & audit<br/>/policies, /audit"]
    end

    subgraph Agent["LangGraph StateGraph"]
        NODES["Node phân loại & quyết định"]
        TOOLS["5 tool chỉ-đọc"]
    end

    subgraph Data["PostgreSQL · Supabase"]
        DB[("customer · account · transaction<br/>ticket · refund_proposal<br/>approval_chain · activity_log")]
    end

    CUS --> UI
    STAFF --> UI
    UI -->|HTTPS| AUTH & INTAKE & ENGINE & APPROVAL & POLICY
    ENGINE --> NODES --> TOOLS
    TOOLS -->|chỉ đọc| DB
    INTAKE & APPROVAL & POLICY --> DB
    APPROVAL -.->|ghi tiền, sau phê duyệt| DB
```

## Thành phần (Component Details)

### Giao diện — `frontend/`

`vinext` (App Router biên dịch sang Cloudflare Workers), React 19, CSS thuần theo hệ token.

Hai cổng tách biệt bằng route và bằng phiên đăng nhập riêng. Phiên nằm trong `sessionStorage` và được đọc qua `useSyncExternalStore`, nên tải lại trang không mất trạng thái và mọi component thấy cùng một nguồn sự thật. Toàn bộ việc gọi backend đi qua một seam duy nhất là [`lib/api.ts`](frontend/lib/api.ts); mã lỗi backend được dịch sang câu tiếng Việt tại đó thay vì rải rác trong màn hình. Giao diện **không tự viết lại câu chữ trạng thái** cho khách hàng — nó hiển thị `state_label` do backend trả về.

| Component / Submodule | Đường dẫn | Chi tiết chức năng |
|---|---|---|
| Cổng Khách hàng | `frontend/app/(customer)` | Xác thực OTP (`/xac-thuc`), gửi khiếu nại (`/khieu-nai`), xem tiến trình ticket (`/theo-doi/[ticketId]`). |
| Cổng Kiểm soát | `frontend/app/nhan-vien` | Đăng nhập staff (`/nhan-vien/dang-nhap`), hàng chờ duyệt (`/nhan-vien`), thẩm định hồ sơ (`/nhan-vien/ho-so`), audit trail (`/nhan-vien/audit`). |
| API Integration Seam | `frontend/lib/api.ts` | Độc đạo giao tiếp REST API, chuyển đổi error code sang thông báo tiếng Việt chuẩn hóa. |
| Session Store | `frontend/lib/session.ts` | Đồng bộ JWT token phiên làm việc qua `sessionStorage` và `useSyncExternalStore`. |

### API & Middleware — `src/api/`, `src/middleware/`

FastAPI trên Python 3.11+. Mỗi router sở hữu một chặng nghiệp vụ: xác thực, tiếp nhận, điều phối điều tra, phê duyệt, chính sách và truy vết.

| Router / Middleware | File | Chi tiết endpoint & chức năng |
|---|---|---|
| Auth Router | `src/api/auth.py` | `POST /auth/verify` (OTP 6 số khách hàng), `POST /auth/staff/login` (nhân viên). |
| Complaints & Tickets | `src/api/complaints.py`, `tickets.py` | `POST /complaints` (tạo khiếu nại), `GET /tickets/{id}` (xem tiến trình & guardrail G1). |
| Proposals & Queue | `src/api/proposals.py`, `approval_queue.py` | `POST /proposals/{id}/approve`, `reject`, `execute`, `GET /approval-queue` (hàng chờ L1-L4). |
| Policies | `src/api/policies.py` | `GET /policies` (tra cứu danh mục quy định tài chính). |
| RBAC Middleware | `src/middleware/rbac.py` | Kiểm soát quyền truy cập theo role và approver tier trong JWT token. |
| PDPA Filter | `src/middleware/pdpa_filter.py` | Tự động mã hóa SHA-256 đối với các trường thông tin cá nhân nhạy cảm. |

### Agent điều tra — `src/agents/`

LangGraph `StateGraph` với state là `AgentState`. Đồ thị đi qua các node phân loại và quyết định, gọi năm tool chỉ-đọc:

`get_transaction_status` · `get_transaction_history` · `check_duplicate_transaction` · `check_partner_bank_status` · `check_fraud_signal`

Năm tool này **không** được expose thành REST API công khai. Mọi tool đều áp owner guard: dữ liệu giao dịch chỉ đọc được cho đúng chủ tài khoản đã xác thực.

```mermaid
graph LR
    START --> INV["Điều tra & phân loại"]
    INV --> GUARD{"Guardrail + HITL"}
    GUARD -->|cần hành động tiền| PROP["Lập đề xuất"]
    GUARD -->|không cần| NOACT["Giải thích + căn cứ"]
    GUARD -->|chờ đối tác| WAIT["Chờ đối soát"]
    GUARD -->|nghi vấn| FRAUD["Chuyển an ninh"]
    PROP --> RESP["Sinh phản hồi khách"]
    NOACT --> RESP
    WAIT --> RESP
    FRAUD --> RESP
    RESP --> END
```

Không có cạnh nào từ `PROP` đi tới thực thi. Đề xuất chỉ chuyển sang trạng thái chờ duyệt.

### Phê duyệt HITL & Services — `src/services/`

Định tuyến cấp duyệt theo hạn mức, điểm rủi ro, tần suất khiếu nại 30 ngày và cờ gian lận. Duyệt kép ở cấp L4 được bảo vệ bằng `RLock`. Thực thi hoàn tiền chạy sau phê duyệt với `idempotency_key` và tái kiểm `txn_snapshot`: nếu trạng thái giao dịch đã đổi giữa lúc lập đề xuất và lúc duyệt, lệnh bị hủy và hồ sơ quay lại hàng chờ.

| Service Module | File | Chi tiết nghiệp vụ |
|---|---|---|
| Approval Engine | `src/services/approval_service.py` | Định tuyến hạn mức (L1 < 1M, L2 < 5M, L3 < 20M, L4 ≥ 20M), `RLock` duyệt kép L4, tái kiểm snapshot giao dịch. |
| Policy Registry | `src/services/policy_service.py` | Tra cứu căn cứ điều khoản theo `clause_code` và khoảng hiệu lực ngày phát sinh. |
| Audit Logger | `src/services/logging_service.py` | Ghi nhật ký append-only, SHA-256 hash PII, phân quyền xem cho L4/Security. |
| Business Calendar | `src/services/business_days.py` | Tính toán thời hạn SLA dựa trên ngày làm việc thực tế và nghỉ lễ ngân hàng. |

### Dữ liệu & Persistence — `src/models/`, `src/services/db.py`

SQLAlchemy 2.0 trên SQLite (local) hoặc PostgreSQL 16 (production). Bảng persistence của chặng phê duyệt dùng chính `DATABASE_URL` của ứng dụng, với câu `INSERT ... ON CONFLICT` viết theo dialect đang chạy.

**Toàn bộ trạng thái nghiệp vụ nằm trong database.** Store trong bộ nhớ chỉ là bộ nhớ đệm làm việc; khi tiến trình khởi động lại, ticket được dựng lại từ bảng SQL và proposal được nạp lại từ bảng persistence. Điều này bắt buộc trên hạ tầng container có filesystem tạm thời như Render.

| DB Model | Bảng SQL | Chức năng chi tiết |
|---|---|---|
| `Customer`, `Account` | `customers`, `accounts` | Lưu trữ thông tin khách hàng, số tài khoản ví và số dư khả dụng. |
| `Transaction` | `transactions` | Lưu vết biến động tài chính (loại GD, số tiền, trạng thái, timestamp). |
| `Ticket` | `tickets` | Quản lý tiến trình xử lý khiếu nại và trạng thái `state_label`. |
| `RefundProposal`, `ApprovalChain` | `refund_proposals`, `approval_chains` | Lưu trữ đề xuất hoàn tiền và nhật ký phê duyệt theo cấp nhân viên. |


## Ranh giới an toàn

| Ranh giới | Thực thi ở đâu | Kiểm bằng |
|---|---|---|
| Điều tra không ghi dữ liệu | Đồ thị agent không có cạnh tới thực thi | `test_agents/test_security_boundaries.py` |
| Mọi hoàn tiền qua người duyệt | Route phê duyệt yêu cầu credential nhân viên | `test_api/test_approval.py`, `e2e_smoke.py` |
| Chỉ chủ tài khoản đọc được dữ liệu của mình | Owner guard trong từng tool và từng route | `test_agents/test_security_boundaries.py` |
| Không vượt cấp phê duyệt | Middleware RBAC theo `recommended_tier` | `test_api/test_staff_portal.py` |
| Duyệt kép L4 không race | `RLock` quanh vùng quyết định | `test_api/test_concurrency_and_sync.py` |
| Thực thi không lặp | `idempotency_key` + tái kiểm snapshot | `test_services/test_approval_service.py` |
| Không nói "đã hoàn tiền" trước khi thực thi | Guardrail G1 ở tầng đọc ticket | `e2e_smoke.py`, assert trong `src/api/tickets.py` |
| Audit trail chỉ dành cho vai trò giám sát | Kiểm cấp trong route audit | `test_api/test_staff_portal.py` |
| Production không chạy bằng secret mặc định | Validator trong `src/config.py` | Ứng dụng dừng lúc khởi động |

## Triển khai

```mermaid
graph LR
    subgraph CF["Cloudflare Workers"]
        FE["Giao diện"]
    end
    subgraph RD["Render"]
        BE["API + Agent<br/>Docker"]
    end
    subgraph SB["Supabase"]
        PG[("PostgreSQL 16")]
    end
    U["Người dùng"] --> FE -->|HTTPS| BE --> PG
```

Ba thành phần deploy độc lập. Địa chỉ backend được nhúng vào bundle giao diện lúc build, nên đổi backend thì phải build lại frontend. Chi tiết ở [tài liệu triển khai và CI](docs/03-ky-thuat/04-trien-khai-va-ci.md).

Bản tự chạy trên hạ tầng riêng dùng `docker compose up --build -d`, gồm cả ba tầng trong một stack.

## Quyết định thiết kế

| Quyết định | Lựa chọn | Lý do |
|---|---|---|
| Ranh giới HITL | Ở tầng đồ thị luồng | Lời nhắc có thể bị bỏ qua; cấu trúc đồ thị thì không |
| Orchestration | LangGraph StateGraph | Kiểm soát chặt điều kiện chuyển nhánh, tránh vòng lặp vô tận |
| Số liệu trong kết luận | Lấy từ tool, không do LLM sinh | Loại bỏ rủi ro bịa trạng thái và số tiền giao dịch |
| Căn cứ chính sách | Registry có `clause_code` và khoảng hiệu lực | Sửa chính sách không phải sửa code; hồ sơ cũ vẫn xét đúng luật cũ |
| Lưu trạng thái | Database đang cấu hình, không phải bộ nhớ | Container restart thường xuyên; mất hồ sơ đang xử lý là không chấp nhận được |
| Câu chữ cho khách | Backend trả `state_label` | Một nguồn sự thật, kiểm được bằng test phủ định |
| Phiên nhân viên | Token đã ký, không phải mã nhân viên thô | Không thể mạo danh người duyệt từ trình duyệt |
| Giao diện | `vinext` trên Cloudflare Workers | Kế thừa mã nguồn hiện có; deploy edge không cần máy chủ Node |

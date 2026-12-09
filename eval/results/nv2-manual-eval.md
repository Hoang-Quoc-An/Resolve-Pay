# NV2 G2 manual evaluation

Ngày chạy: 2026-08-12  
Branch: `feature/nv2-g2-integration`  
Database: SQLite file-backed, khởi tạo và seed bằng `python -m src.services.db --seed`

> File này chỉ lưu output thực tế. Không chứa API key, connection string hoặc dữ liệu ngoài seed demo.

## Evidence Role 2

### 1. Tra cứu đúng chủ

Input:

```json
{"tx_id":"GD-3003","authenticated_user_id":"cus_882"}
```

Output:

```json
{"tx_id":"GD-3003","status":"SUCCESS","amount":3200000,"currency":"VND","owner_id":"cus_882","counterparty_id":null,"money_deducted":true,"created_at":"2026-08-05T09:00:00Z"}
```

### 2. Chặn truy cập khác chủ

Input:

```json
{"tx_id":"GD-9999","authenticated_user_id":"cus_882"}
```

Output:

```json
{"error_code":"NOT_OWNER","message":"Bạn không có quyền truy cập dữ liệu này."}
```

Không có field giao dịch của `cus_777` trong response.

### 3. Phát hiện giao dịch trùng

Input:

```json
{"tx_id":"GD-3003","authenticated_user_id":"cus_882"}
```

Output:

```json
{"duplicate_confirmed":true,"matched_tx_id":"GD-3004","duplicate_amount":3200000,"source":"internal","time_gap_seconds":8}
```

### 4. Partner delayed

Input:

```json
{"tx_id":"GD-2002"}
```

Output:

```json
{"partner_status":"delayed","eta_hours":6,"partner_reference":"BANK-REF-5521"}
```

### 5. Partner timeout

Input:

```json
{"tx_id":"GD-PARTNER-TIMEOUT"}
```

Output:

```json
{"error_code":"PARTNER_TIMEOUT","message":"Ngân hàng đối tác không phản hồi trong thời gian cho phép."}
```

## G2 Engine output

Input ticket dùng `GD-3003`, `acc_882`, authenticated user `cus_882`, category `tru_tien_hai_lan`.

Observed output (proposal ID là giá trị sinh động của đúng lượt chạy này):

```json
{
  "tx_status":"SUCCESS",
  "history_tx_ids":["GD-3003","GD-3004"],
  "duplicate_info":{
    "duplicate_confirmed":true,
    "matched_tx_id":"GD-3004",
    "duplicate_amount":3200000,
    "source":"internal",
    "time_gap_seconds":8
  },
  "classification":"trung_lap_ky_thuat",
  "proposal":{
    "proposal_id":"RP-717A2A",
    "ticket_id":"TCK-G2-GD-3003",
    "amount":3200000,
    "option":"hoan_tien_giao_dich_trung",
    "risk_score":"low",
    "status":"AWAITING_APPROVAL",
    "evidence":["matched_tx_GD-3004","internal_dup_confirmed"],
    "created_by":"AI_AGENT"
  },
  "state":"PENDING_APPROVAL"
}
```

Engine response:

```text
Hệ thống đã tiếp nhận khiếu nại tru_tien_hai_lan và tạo đề xuất xử lý hoàn tiền 3,200,000 VNĐ (Mã đề xuất: RP-717A2A). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định an toàn. Trạng thái hiện tại: Đang chờ duyệt.
```

## LLM thật của Role 3

Trạng thái: `PASS` — gọi trực tiếp `get_llm()` của Role 3 với model cấu hình `gpt-4o-mini`; không mock.

Prompt chỉ được cấp evidence từ tool (`amount=3200000`, `transaction_status=SUCCESS`, `proposal_status=AWAITING_APPROVAL`) và guardrail không được tuyên bố đã hoàn tiền. Không sử dụng mock LLM cho evidence này.

Output thực tế:

```text
Đề xuất hoàn 3.200.000 VND đang chờ duyệt. Xin vui lòng chờ thông tin cập nhật từ chúng tôi.
```

Validation: chỉ có số tiền từ tool, trạng thái là chờ duyệt và không có tuyên bố tiền đã được hoàn.

## Automated verification

```text
pytest -q tests/test_integration/test_duplicate_complaint_flow.py
5 passed
```

```text
make check
PASS — Ruff lint pass, Ruff format check pass, 87 tests pass
```

```text
docker compose config --quiet
PASS
```

## Docker/PostgreSQL runtime evidence

```text
docker compose up --build --detach
PASS — backend healthy, database healthy
```

```json
{"status":"ok","env":"development","database":"ready"}
```

Flow G2 chạy bên trong backend container, dùng PostgreSQL service thật:

```json
{"tx_status":"SUCCESS","history_tx_ids":["GD-3003","GD-3004"],"duplicate_info":{"duplicate_confirmed":true,"matched_tx_id":"GD-3004","duplicate_amount":3200000,"source":"internal","time_gap_seconds":8},"proposal_amount":3200000,"proposal_status":"AWAITING_APPROVAL","state":"PENDING_APPROVAL"}
```

REST flow `TCK-DEMO-G2-001` cũng trả `classification=trung_lap_ky_thuat`, `state=PENDING_APPROVAL`; endpoint proposal trả amount `3200000`, tier `L3`, status `AWAITING_APPROVAL` và evidence `matched_tx_GD-3004`. LangSmith project `ai20k-agent` đã nhận các run `get_transaction_status`, `get_transaction_history`, `check_duplicate_transaction`, `guardrail_and_hitl` và `generate_cskh_response`.

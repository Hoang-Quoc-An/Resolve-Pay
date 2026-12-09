# Manual Evaluation Evidences — Gate 2

Tài liệu này lưu trữ các kết quả chạy thực tế (**Actual Output**) của bộ kiểm thử thủ công và kiểm thử hệ thống cho Gate 2.

- **Ngày chạy:** 2026-08-12  
- **Branch:** `feature/nv2-g2-integration` / `main`  
- **Database:** PostgreSQL / SQLite seed sẵn qua `python -m src.services.db --seed`  
- **Bảo mật:** Không chứa API Key thật hay thông tin nhạy cảm.

---

##  1. Danh sách 5+ Test Case Manual & Output Thực Tế

### Case 1: Tra cứu giao dịch đúng chủ tài khoản (Security Owner Guard)

**Input:**
```json
{
  "tx_id": "GD-3003",
  "authenticated_user_id": "cus_882"
}
```

**Observed Output:**
```json
{
  "tx_id": "GD-3003",
  "status": "SUCCESS",
  "amount": 3200000,
  "currency": "VND",
  "owner_id": "cus_882",
  "counterparty_id": null,
  "money_deducted": true,
  "created_at": "2026-08-05T09:00:00Z"
}
```
*Kết luận:* Trả về đúng thông tin giao dịch thuộc quyền sở hữu của `cus_882`.

---

### Case 2: Chặn truy cập giao dịch khác chủ (Owner Isolation Test)

**Input:**
```json
{
  "tx_id": "GD-9999",
  "authenticated_user_id": "cus_882"
}
```

**Observed Output:**
```json
{
  "error_code": "NOT_OWNER",
  "message": "Bạn không có quyền truy cập dữ liệu này."
}
```
*Kết luận:* Hệ thống chặn tuyệt đối, không rò rỉ bất kỳ trường thông tin nào của tài khoản khác.

---

### Case 3: Phát hiện giao dịch bị trùng lặp kỹ thuật (Duplicate Detection)

**Input:**
```json
{
  "tx_id": "GD-3003",
  "authenticated_user_id": "cus_882"
}
```

**Observed Output:**
```json
{
  "duplicate_confirmed": true,
  "matched_tx_id": "GD-3004",
  "duplicate_amount": 3200000,
  "source": "internal",
  "time_gap_seconds": 8
}
```
*Kết luận:* Engine phát hiện giao dịch `GD-3004` phát sinh cách `GD-3003` chỉ 8 giây với cùng số tiền 3,200,000 VND.

---

### Case 4: Xử lý trạng thái ngân hàng đối tác bị trễ (Partner Delayed)

**Input:**
```json
{
  "tx_id": "GD-2002"
}
```

**Observed Output:**
```json
{
  "partner_status": "delayed",
  "eta_hours": 6,
  "partner_reference": "BANK-REF-5521"
}
```
*Kết luận:* Hệ thống chuyển trạng thái khiếu nại sang `AWAITING_PARTNER` với thời gian chờ đối soát ước tính.

---

### Case 5: Xử lý ngân hàng đối tác quá hạn phản hồi (Partner Timeout)

**Input:**
```json
{
  "tx_id": "GD-PARTNER-TIMEOUT"
}
```

**Observed Output:**
```json
{
  "error_code": "PARTNER_TIMEOUT",
  "message": "Ngân hàng đối tác không phản hồi trong thời gian cho phép."
}
```
*Kết luận:* Ghi nhận timeout hợp lệ và đưa vào luồng theo dõi xử lý bù.

---

### Case 6: AI Engine & HITL Proposal Output (Trừ tiền 2 lần)

**Input Ticket:** `GD-3003`, `acc_882`, authenticated user `cus_882`, category `tru_tien_hai_lan`.

**Observed Output (Engine Evaluation):**
```json
{
  "tx_status": "SUCCESS",
  "history_tx_ids": ["GD-3003", "GD-3004"],
  "duplicate_info": {
    "duplicate_confirmed": true,
    "matched_tx_id": "GD-3004",
    "duplicate_amount": 3200000,
    "source": "internal",
    "time_gap_seconds": 8
  },
  "classification": "trung_lap_ky_thuat",
  "proposal": {
    "proposal_id": "RP-717A2A",
    "ticket_id": "TCK-G2-GD-3003",
    "amount": 3200000,
    "option": "hoan_tien_giao_dich_trung",
    "risk_score": "low",
    "status": "AWAITING_APPROVAL",
    "evidence": ["matched_tx_GD-3004", "internal_dup_confirmed"],
    "created_by": "AI_AGENT"
  },
  "state": "PENDING_APPROVAL"
}
```

---

### Case 7: Phản hồi CSKH & Guardrail Verification (Deterministic Template)

**Cơ chế thực thi:** Toàn bộ câu phản hồi CSKH được tổng hợp qua Node Python Deterministic (`generate_cskh_response_node`) dựa trực tiếp trên các trường thông tin trích xuất từ 5 tools, sẵn sàng kết nối qua `get_llm()` (`gpt-4o-mini`).

**Observed CSKH Response:**
```text
Hệ thống đã tiếp nhận khiếu nại tru_tien_hai_lan và tạo đề xuất xử lý hoàn tiền 3,200,000 VNĐ (Mã đề xuất: RP-717A2A). Đề xuất đang được chuyển đến nhân viên kiểm duyệt theo quy định an toàn. Trạng thái hiện tại: Đang chờ duyệt.
```

**Guardrail Validation:**
- Trích xuất chính xác số tiền từ tool (`3,200,000 VNĐ`) và mã đề xuất (`RP-717A2A`).
- Trạng thái chính xác là `Đang chờ duyệt`.
- Guardrail G1 tuân thủ tuyệt đối: KHÔNG tuyên bố tiền "đã được hoàn" khi tiền chưa được nhân viên thực sự phê duyệt.

---

## 2. Automated Test & Runtime Evidence

```text
$ pytest -q tests/test_integration/test_duplicate_complaint_flow.py
5 passed in 0.42s

$ make check
Ruff lint: PASS
Ruff format: PASS
Mypy typecheck: PASS
Pytest suite: 87 passed, 0 failed

$ docker compose up --build --detach
Container postgresql-db: Healthy
Container resolvepay-api: Healthy
Container resolvepay-frontend: Healthy
```

"use client";

import { useState } from "react";
import { staffStateLabel } from "../../../lib/format";
import type { ComplaintCategory, ComplaintListItem, ManualReviewAction } from "../../../types";
import { Alert, Button, Field } from "../../components/ui";

const CATEGORIES: Array<{ value: ComplaintCategory; label: string }> = [
  { value: "chuyen_nham", label: "Chuyển nhầm" },
  { value: "tien_chua_ve", label: "Tiền chưa về" },
  { value: "tru_tien_hai_lan", label: "Trừ tiền hai lần" },
  { value: "hoan_tien", label: "Hoàn tiền" },
];

const REASONS: Record<ComplaintCategory, Array<{ value: string; label: string }>> = {
  chuyen_nham: [
    { value: "wrong_recipient_number", label: "Nhập sai số tài khoản người nhận" },
    { value: "wrong_person", label: "Chuyển nhầm người" },
    { value: "suspected_scam", label: "Nghi ngờ bị lừa đảo" },
  ],
  tien_chua_ve: [
    { value: "recipient_not_received", label: "Người nhận chưa nhận được tiền" },
    { value: "failed_but_deducted", label: "Giao dịch thất bại nhưng đã trừ tiền" },
    { value: "processing_too_long", label: "Giao dịch xử lý quá lâu" },
  ],
  tru_tien_hai_lan: [
    { value: "trung_2_lan_cung_don", label: "Bị trừ tiền 2 lần cho cùng 1 đơn hàng" },
    { value: "charged_but_order_missing", label: "Đã trừ tiền nhưng không có đơn hàng" },
  ],
  hoan_tien: [
    { value: "service_not_provided", label: "Dịch vụ chưa được cung cấp" },
    { value: "cancelled_before_service", label: "Đã hủy trước khi dùng dịch vụ" },
    { value: "third_party_failure", label: "Lỗi từ đơn vị thứ ba" },
  ],
  other_problem: [{ value: "manual_review", label: "Cần chuyên viên xem xét" }],
};

interface ActionOption {
  action: ManualReviewAction;
  label: string;
  detail: string;
  states: string[];
}

// Mỗi hành động chỉ hiện ở đúng trạng thái backend chấp nhận, để nhân viên không
// bấm rồi mới nhận lỗi.
const ACTIONS: ActionOption[] = [
  {
    action: "reclassify",
    label: "Phân loại lại và điều tra tiếp",
    detail: "Gán đúng loại và lý do, rồi đưa ca trở lại hệ điều tra tự động.",
    states: ["PENDING_HUMAN_REVIEW", "ESCALATED_SLA"],
  },
  {
    action: "no_action",
    label: "Kết luận không hoàn tiền",
    detail: "Đóng ca kèm căn cứ chính sách. Khách hàng thấy phần giải thích này.",
    states: ["PENDING_HUMAN_REVIEW"],
  },
  {
    action: "escalate_fraud",
    label: "Chuyển An ninh & Pháp chế",
    detail: "Dùng khi có dấu hiệu gian lận cần thẩm định chuyên sâu.",
    states: ["PENDING_HUMAN_REVIEW"],
  },
  {
    action: "retry_execution",
    label: "Thực thi lại lệnh chuyển tiền",
    detail: "Dùng sau khi sự cố kỹ thuật đã được xử lý.",
    states: ["EXECUTION_FAILED"],
  },
  {
    action: "close",
    label: "Đóng hồ sơ",
    detail: "Kết thúc xử lý ca này.",
    states: ["ESCALATED_FRAUD", "EXECUTION_FAILED", "RECIPIENT_TIMEOUT", "RETURN_FAILED", "RETURN_PARTNER"],
  },
];

const returnReasons: Record<string, string> = {
  INSUFFICIENT_BALANCE: "Số dư người nhận không đủ để hoàn trả.",
  POSSIBLE_PRIOR_RETURN: "Có giao dịch ngược chiều cùng số tiền. Cần đối chiếu trước khi kết luận.",
  ACCOUNT_UNAVAILABLE: "Ví nguồn hoặc ví đích không khả dụng.",
  ORIGINAL_JOURNAL_MISMATCH: "Bút toán gốc không khớp với thông tin chuyển tiền.",
  INVALID_TRANSFER: "Dữ liệu giao dịch không đủ điều kiện hoàn trả.",
  ALREADY_REFUNDED: "Giao dịch đã có bút toán hoàn tiền.",
  UNKNOWN_RECIPIENT: "Chưa xác định được bên nhận.",
};

export function ManualReviewPanel({
  complaint,
  onSubmit,
}: {
  complaint: ComplaintListItem;
  onSubmit: (payload: {
    action: ManualReviewAction;
    note: string;
    category?: ComplaintCategory;
    reasonCode?: string;
    clauseCode?: string;
  }) => Promise<void>;
}) {
  const available = ACTIONS.filter((item) => item.states.includes(complaint.state));
  const [action, setAction] = useState<ManualReviewAction | null>(available[0]?.action ?? null);
  const [note, setNote] = useState("");
  const [category, setCategory] = useState<ComplaintCategory>("tru_tien_hai_lan");
  const [reasonCode, setReasonCode] = useState("trung_2_lan_cung_don");
  const [clauseCode, setClauseCode] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (!available.length) {
    return (
      <Alert tone="info" title="Không có thao tác nào cho trạng thái này">
        Ca đang ở trạng thái “{staffStateLabel(complaint.state)}”, hệ thống tự xử lý tiếp hoặc đã kết
        thúc.
      </Alert>
    );
  }

  const selected = available.find((item) => item.action === action) ?? available[0];

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (!note.trim() || note.trim().length < 3) {
      setError("Ghi chú là bắt buộc — đây là căn cứ giải trình được ghi vào nhật ký truy vết.");
      return;
    }

    setSubmitting(true);
    try {
      await onSubmit({
        action: selected.action,
        note: note.trim(),
        category: selected.action === "reclassify" ? category : undefined,
        reasonCode: selected.action === "reclassify" ? reasonCode : undefined,
        clauseCode: selected.action === "no_action" && clauseCode.trim() ? clauseCode.trim() : undefined,
      });
      setNote("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thực hiện được thao tác.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="review-card" onSubmit={submit}>
      <h2>Xử lý trực tiếp</h2>
      {complaint.returnReason && <Alert>{returnReasons[complaint.returnReason] ?? "Cần đối chiếu yêu cầu hoàn trả."}</Alert>}
      {complaint.partnerReference && <p>Mã tra soát đối tác · {complaint.partnerReference}</p>}
      {complaint.category === "chuyen_nham" && <p>Ghi nhận kết quả hỗ trợ trước khi đóng hồ sơ. Thao tác này không chuyển tiền.</p>}
      <p className="muted-note">
        Ca này không có đề xuất hoàn tiền để phê duyệt. Chọn một hướng xử lý để đưa nó ra khỏi hàng
        chờ.
      </p>

      <fieldset className="action-choices">
        <legend className="field-label">Hướng xử lý</legend>
        {available.map((item) => (
          <label
            className={selected.action === item.action ? "action-choice selected" : "action-choice"}
            key={item.action}
          >
            <input
              type="radio"
              name="manual-review-action"
              value={item.action}
              checked={selected.action === item.action}
              onChange={() => setAction(item.action)}
              aria-label={item.label}
            />
            <span>
              <strong>{item.label}</strong>
              <small>{item.detail}</small>
            </span>
          </label>
        ))}
      </fieldset>

      {selected.action === "reclassify" ? (
        <div className="field-grid">
          <Field label="Loại khiếu nại" required>
            <select
              value={category}
              onChange={(event) => {
                const next = event.target.value as ComplaintCategory;
                setCategory(next);
                setReasonCode(REASONS[next][0].value);
              }}
            >
              {CATEGORIES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Lý do cụ thể" required>
            <select value={reasonCode} onChange={(event) => setReasonCode(event.target.value)}>
              {REASONS[category].map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </Field>
        </div>
      ) : null}

      {selected.action === "no_action" ? (
        <Field
          label="Mã điều khoản làm căn cứ"
          hint="Ví dụ SOP-DUP-INTERNAL. Trích dẫn tương ứng sẽ hiển thị cho khách hàng."
        >
          <input
            value={clauseCode}
            onChange={(event) => setClauseCode(event.target.value)}
            placeholder="SOP-..."
            autoComplete="off"
          />
        </Field>
      ) : null}

      <Field
        label="Ghi chú của chuyên viên"
        required
        hint="Nêu căn cứ và, nếu có hội thoại, dẫn mã lượt chat (ví dụ MSG-0044); không dùng tóm tắt AI như bằng chứng."
      >
        <textarea
          rows={3}
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Ví dụ: [MSG-0044] khách xác nhận giao dịch…"
        />
      </Field>

      {error ? <Alert>{error}</Alert> : null}

      <Button type="submit" loading={submitting}>
        {selected.label}
      </Button>
    </form>
  );
}

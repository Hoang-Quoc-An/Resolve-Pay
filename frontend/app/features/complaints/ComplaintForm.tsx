"use client";

import { useEffect, useMemo, useState } from "react";
import { getIntakeSchema, type IntakeSchema } from "../../../lib/api";
import { formatMoney } from "../../../lib/format";
import type { ComplaintCategory, ComplaintDraft, Transaction } from "../../../types";
import { Alert, Badge, Button, EmptyState, Field } from "../../components/ui";

const categories: Array<{ value: ComplaintCategory; title: string; description: string }> = [
  { value: "chuyen_nham", title: "Chuyển nhầm", description: "Chuyển tới sai người nhận" },
  { value: "tien_chua_ve", title: "Tiền chưa về", description: "Đã trừ tiền nhưng bên nhận chưa có" },
  { value: "tru_tien_hai_lan", title: "Trừ tiền hai lần", description: "Cùng một đơn hàng bị ghi nợ lặp" },
  { value: "hoan_tien", title: "Hoàn tiền", description: "Dịch vụ lỗi hoặc chưa được cung cấp" },
  { value: "other_problem", title: "Vấn đề khác", description: "Chưa thuộc các luồng trên; chuyên viên sẽ xem xét" },
];

const reasons: Record<ComplaintCategory, Array<{ value: string; label: string }>> = {
  chuyen_nham: [
    { value: "wrong_recipient_number", label: "Nhập sai số tài khoản người nhận" },
    { value: "wrong_person", label: "Chuyển nhầm người" },
    { value: "suspected_scam", label: "Nghi ngờ bị lừa đảo" },
    { value: "other", label: "Lý do khác" },
  ],
  tien_chua_ve: [
    { value: "recipient_not_received", label: "Người nhận chưa nhận được tiền" },
    { value: "failed_but_deducted", label: "Giao dịch thất bại nhưng đã trừ tiền" },
    { value: "processing_too_long", label: "Giao dịch xử lý quá lâu" },
    { value: "other", label: "Lý do khác" },
  ],
  tru_tien_hai_lan: [
    { value: "trung_2_lan_cung_don", label: "Bị trừ tiền 2 lần cho cùng 1 đơn hàng" },
    { value: "charged_but_order_missing", label: "Đã trừ tiền nhưng không có đơn hàng" },
    { value: "other", label: "Lý do khác" },
  ],
  hoan_tien: [
    { value: "service_not_provided", label: "Dịch vụ chưa được cung cấp" },
    { value: "cancelled_before_service", label: "Đã hủy trước khi dùng dịch vụ" },
    { value: "third_party_failure", label: "Lỗi từ đơn vị thứ ba" },
    { value: "other", label: "Lý do khác" },
  ],
  other_problem: [{ value: "manual_review", label: "Chuyên viên cần xem xét" }],
};

const FALLBACK_MERCHANT_TYPES = [
  { value: "hoc_phi", label: "Học phí" },
  { value: "hoa_don_dich_vu", label: "Hóa đơn dịch vụ" },
  { value: "nap_dien_thoai", label: "Nạp điện thoại" },
  { value: "ung_dung_ben_thu_ba", label: "Ứng dụng bên thứ ba" },
  { value: "khac", label: "Khác" },
];

const STEP_LABELS = ["Loại khiếu nại", "Chọn giao dịch", "Bổ sung thông tin"];
const MAX_ATTACHMENTS = 3;

export function ComplaintForm({
  transactions,
  maskedPhone,
  onSubmit,
  onCancel,
  initialTransaction,
  initialCategory,
  initialNote,
}: {
  transactions: Transaction[];
  maskedPhone: string;
  onSubmit: (draft: ComplaintDraft) => Promise<void>;
  onCancel: () => void;
  initialTransaction?: Transaction | null;
  initialCategory?: ComplaintCategory | null;
  initialNote?: string;
}) {
  // Danh mục lấy từ bản workflow đang chạy: thêm một nhánh trong registry phải
  // kèm đường cho khách chọn vào nhánh đó, nếu không là mở khóa nửa luồng.
  // Registry không tải được thì rơi về hằng số — mất một nhánh mới còn hơn mất
  // cả cổng tiếp nhận.
  const [schema, setSchema] = useState<IntakeSchema | null>(null);
  useEffect(() => {
    let cancelled = false;
    getIntakeSchema()
      .then((value) => {
        if (!cancelled) setSchema(value);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  // Trợ lý chỉ lưu nháp sau khi khách đã xác nhận.  Vì loại khiếu nại đã rõ,
  // đưa khách thẳng tới bước chọn giao dịch thay vì bắt chọn lại cùng một loại.
  const [step, setStep] = useState(initialCategory ? 2 : 1);
  const [category, setCategory] = useState<ComplaintCategory | null>(initialCategory ?? null);
  const [transaction, setTransaction] = useState<Transaction | null>(initialTransaction ?? null);
  const [reasonCode, setReasonCode] = useState(() => initialCategory ? reasons[initialCategory][0].value : "");
  const [note, setNote] = useState(initialNote ?? "");
  const [merchantType, setMerchantType] = useState("hoc_phi");
  const [serviceDelivered, setServiceDelivered] = useState("false");
  const [attachments, setAttachments] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  /**
   * Lọc theo khoảng ngày, tính bằng giờ địa phương.
   *
   * `createdAtIso` là mốc UTC, còn dòng ngày khách đọc trên mỗi hàng đã được
   * đổi sang giờ địa phương. Dựng biên từ chuỗi `YYYY-MM-DD` mà không kèm `Z`
   * nên trình duyệt hiểu là nửa đêm địa phương — khớp đúng con số khách nhìn
   * thấy, thay vì lệch một ngày ở các múi giờ lệch UTC như Việt Nam.
   */
  const visibleTransactions = useMemo(() => {
    const from = fromDate ? new Date(`${fromDate}T00:00:00`).getTime() : null;
    const to = toDate ? new Date(`${toDate}T23:59:59.999`).getTime() : null;
    if (from === null && to === null) return transactions;
    return transactions.filter((item) => {
      const at = new Date(item.createdAtIso).getTime();
      if (Number.isNaN(at)) return true;
      if (from !== null && at < from) return false;
      if (to !== null && at > to) return false;
      return true;
    });
  }, [transactions, fromDate, toDate]);

  const filtering = Boolean(fromDate || toDate);
  // Không tự bỏ chọn khi lọc: khách lọc để tìm, không phải để huỷ lựa chọn cũ.
  // Nhưng phải nói rõ, nếu không họ bấm Tiếp tục mà không thấy mình đang chọn gì.
  const selectedHidden =
    transaction !== null && !visibleTransactions.some((item) => item.txId === transaction.txId);

  const reasonOptions = useMemo(
    () => (value: ComplaintCategory) => {
      const fromRegistry = schema?.categories.find((item) => item.value === value)?.reason_codes;
      return fromRegistry?.length ? fromRegistry : reasons[value];
    },
    [schema],
  );
  const merchantTypeOptions = schema?.merchant_types?.length
    ? schema.merchant_types
    : FALLBACK_MERCHANT_TYPES;

  const selectedCategory = useMemo(
    () => categories.find((item) => item.value === category) ?? null,
    [category],
  );

  function selectCategory(value: ComplaintCategory) {
    setCategory(value);
    setReasonCode(reasonOptions(value)[0].value);
  }

  async function finish() {
    if (!transaction || !category) return;
    setSubmitting(true);
    setSubmitError("");
    try {
      await onSubmit({
        category,
        transaction,
        reasonCode,
        note,
        attachments,
        merchantType: category === "hoan_tien" ? merchantType : undefined,
        serviceDelivered: category === "hoan_tien" ? serviceDelivered === "true" : undefined,
      });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Không gửi được khiếu nại.");
      setSubmitting(false);
    }
  }

  return (
    <div className="page complaint-page">
      <div className="page-heading">
        <div>
          <button className="back-link" type="button" onClick={onCancel}>
            ← Hủy và quay lại
          </button>
          <span className="eyebrow">Tiếp nhận khiếu nại</span>
          <h1>Gửi yêu cầu mới</h1>
          <p>Ba bước ngắn. Bạn có thể quay lại bước trước bất cứ lúc nào trước khi gửi.</p>
        </div>
        <Badge tone="success">Đã xác thực · {maskedPhone}</Badge>
      </div>

      <ol className="form-stepper" aria-label="Tiến trình tạo khiếu nại">
        {STEP_LABELS.map((label, index) => {
          const state = step === index + 1 ? "active" : step > index + 1 ? "complete" : "";
          return (
            <li className={state} key={label} aria-current={step === index + 1 ? "step" : undefined}>
              <span aria-hidden="true">{step > index + 1 ? "✓" : index + 1}</span>
              <strong>{label}</strong>
            </li>
          );
        })}
      </ol>

      <section className="form-card">
        {step === 1 ? (
          <>
            <div className="form-section-heading">
              <span>Bước 1/3</span>
              <h2>Bạn đang gặp vấn đề gì?</h2>
              <p>Chọn loại gần nhất với tình huống của bạn.</p>
            </div>
            <div className="category-grid" role="radiogroup" aria-label="Loại khiếu nại">
              {categories.map((item) => (
                <button
                  type="button"
                  role="radio"
                  aria-checked={category === item.value}
                  key={item.value}
                  className={category === item.value ? "category-card selected" : "category-card"}
                  onClick={() => selectCategory(item.value)}
                >
                  <span className="radio-mark" aria-hidden="true" />
                  <strong>{item.title}</strong>
                  <p>{item.description}</p>
                </button>
              ))}
            </div>
          </>
        ) : null}

        {step === 2 ? (
          <>
            <div className="form-section-heading">
              <span>Bước 2/3</span>
              <h2>Chọn giao dịch cần khiếu nại</h2>
              <p>Danh sách lấy từ lịch sử giao dịch gần đây của tài khoản đã xác thực.</p>
            </div>
            <div className="transaction-filter">
              <Field label="Từ ngày">
                <input
                  type="date"
                  value={fromDate}
                  max={toDate || undefined}
                  onChange={(event) => setFromDate(event.target.value)}
                />
              </Field>
              <Field label="Đến ngày">
                <input
                  type="date"
                  value={toDate}
                  min={fromDate || undefined}
                  onChange={(event) => setToDate(event.target.value)}
                />
              </Field>
              <Button
                variant="ghost"
                disabled={!filtering}
                onClick={() => {
                  setFromDate("");
                  setToDate("");
                }}
              >
                Xóa lọc
              </Button>
            </div>

            <p className="transaction-count" aria-live="polite">
              {filtering
                ? `Hiển thị ${visibleTransactions.length}/${transactions.length} giao dịch`
                : `${transactions.length} giao dịch gần đây`}
            </p>

            {selectedHidden && transaction ? (
              <Alert tone="info">
                Giao dịch đang chọn <strong>{transaction.txId}</strong> nằm ngoài khoảng ngày đang
                lọc. Bấm “Tiếp tục” vẫn dùng giao dịch này.
              </Alert>
            ) : null}

            <div className="transaction-list" role="radiogroup" aria-label="Giao dịch">
              {visibleTransactions.map((item) => (
                <button
                  type="button"
                  role="radio"
                  aria-checked={transaction?.txId === item.txId}
                  key={item.txId}
                  className={transaction?.txId === item.txId ? "transaction-row selected" : "transaction-row"}
                  onClick={() => setTransaction(item)}
                >
                  <span className="radio-mark" aria-hidden="true" />
                  <span className="transaction-main">
                    <strong>{item.txId}</strong>
                    <small>{item.createdAt}</small>
                  </span>
                  <span className="transaction-status">{item.status}</span>
                  <strong className="transaction-amount">{formatMoney(item.amount)}</strong>
                </button>
              ))}
              {!visibleTransactions.length ? (
                filtering ? (
                  <EmptyState
                    title="Không có giao dịch trong khoảng ngày này"
                    description="Thử nới rộng khoảng ngày hoặc bấm “Xóa lọc” để xem lại toàn bộ."
                  />
                ) : (
                  <EmptyState
                    title="Chưa có giao dịch gần đây"
                    description="Tài khoản này chưa có giao dịch nào trong danh sách gần đây."
                  />
                )
              ) : null}
            </div>
          </>
        ) : null}

        {step === 3 && selectedCategory ? (
          <>
            <div className="form-section-heading">
              <span>Bước 3/3</span>
              <h2>Bổ sung thông tin</h2>
              <p>Thông tin này giúp hồ sơ được định tuyến đúng ngay lần đầu.</p>
            </div>
            <div className="review-strip">
              <div>
                <span>Loại</span>
                <strong>{selectedCategory.title}</strong>
              </div>
              <div>
                <span>Giao dịch</span>
                <strong>{transaction?.txId ?? "Chưa chọn"}</strong>
              </div>
              <div>
                <span>Số tiền</span>
                <strong>{transaction ? formatMoney(transaction.amount) : "—"}</strong>
              </div>
            </div>

            <div className="form-fields">
              <Field label="Lý do cụ thể" required>
                <select value={reasonCode} onChange={(event) => setReasonCode(event.target.value)}>
                  {reasonOptions(selectedCategory.value).map((item) => (
                    <option value={item.value} key={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </Field>

              {reasonCode === "other" || selectedCategory.value === "other_problem" ? (
                <Alert tone="info" title="Yêu cầu sẽ được chuyên viên xem xét">
                  Lý do ngoài danh sách không đi qua điều tra tự động. Chuyên viên sẽ phân loại lại và
                  liên hệ nếu cần thêm thông tin.
                </Alert>
              ) : null}

              {selectedCategory.value === "hoan_tien" ? (
                <div className="field-grid">
                  <Field label="Loại đơn vị cung cấp">
                    <select value={merchantType} onChange={(event) => setMerchantType(event.target.value)}>
                      {merchantTypeOptions.map((item) => (
                        <option key={item.value} value={item.value}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Bạn đã nhận được dịch vụ chưa?">
                    <select
                      value={serviceDelivered}
                      onChange={(event) => setServiceDelivered(event.target.value)}
                    >
                      <option value="false">Chưa nhận được</option>
                      <option value="true">Đã nhận được</option>
                    </select>
                  </Field>
                </div>
              ) : null}

              <Field
                label="Mô tả của bạn"
                required={selectedCategory.value === "other_problem"}
                hint={selectedCategory.value === "other_problem" ? "Hãy mô tả rõ vấn đề để chuyên viên có thể phân loại và xử lý." : "Không bắt buộc. Mô tả ngắn giúp chuyên viên hiểu nhanh hơn."}
              >
                <textarea
                  rows={4}
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                  placeholder="Ví dụ: tôi chỉ mua một lần nhưng tài khoản bị trừ hai giao dịch liên tiếp."
                />
              </Field>

              <label className="upload-box">
                <span className="upload-mark" aria-hidden="true">
                  ↑
                </span>
                <strong>Đính kèm bằng chứng</strong>
                <small>PNG, JPG hoặc PDF · tối đa {MAX_ATTACHMENTS} tệp</small>
                <input
                  type="file"
                  accept="image/*,.pdf"
                  multiple
                  onChange={(event) =>
                    setAttachments(
                      Array.from(event.target.files ?? [])
                        .slice(0, MAX_ATTACHMENTS)
                        .map((file) => file.name),
                    )
                  }
                />
              </label>
              {attachments.length ? (
                <ul className="attachment-list">
                  {attachments.map((name) => (
                    <li key={name}>{name}</li>
                  ))}
                </ul>
              ) : null}

              {submitError ? <Alert>{submitError}</Alert> : null}
            </div>
          </>
        ) : null}

        <div className="form-actions">
          <Button variant="ghost" onClick={() => (step === 1 ? onCancel() : setStep(step - 1))}>
            {step === 1 ? "Hủy" : "Quay lại"}
          </Button>
          {step < 3 ? (
            <Button
              onClick={() => setStep(step + 1)}
              disabled={(step === 1 && !category) || (step === 2 && !transaction)}
            >
              Tiếp tục
            </Button>
          ) : (
            <Button onClick={finish} loading={submitting} disabled={!transaction || (category === "other_problem" && !note.trim())}>
              Gửi khiếu nại
            </Button>
          )}
        </div>
      </section>
    </div>
  );
}

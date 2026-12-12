"use client";

/** Deliberately opt-in demo aid; callers do not render it unless their public flag is enabled. */
export function ScenarioPanel({ value, onChange, payment = false }: { value: string; onChange: (value: string) => void; payment?: boolean }) {
  const options = payment
    ? [["normal", "Bình thường"], ["timeout_after_debit", "Quá thời gian sau khi trừ tiền"], ["blocked_before_debit", "Chặn trước khi trừ"], ["double_click", "Bấm hai lần"], ["hold_unreleased", "Giữ tiền chưa giải tỏa"]]
    : [["normal", "Chuyển ví thường"], ["partner_delayed", "Đối tác chậm"], ["partner_failed", "Đối tác lỗi"], ["partner_on_time", "Đối tác đã xử lý"], ["partner_success", "Ví liên kết đã nhận tiền · thử chuyển nhầm"]];
  return <aside className="alert alert-info" aria-label="Công cụ mô phỏng">
    <strong>Công cụ mô phỏng — tạo dữ liệu thử nghiệm</strong>
    <p>Các giao dịch tạo từ đây được gắn cờ mô phỏng và chỉ dùng để kiểm thử.</p>
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      {options.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select>
  </aside>;
}

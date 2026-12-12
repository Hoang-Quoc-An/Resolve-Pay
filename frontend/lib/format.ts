import type { ApprovalStatus, RiskScore } from "../types";

export function formatMoney(amount: number): string {
  return `${Math.round(amount).toLocaleString("vi-VN")}đ`;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

/** Khoảng cách tới hạn SLA, viết bằng chữ và số thay vì chỉ dựa vào màu. */
export function formatCountdown(deadline: string | null | undefined, now: number = Date.now()): {
  label: string;
  overdue: boolean;
  urgent: boolean;
} {
  if (!deadline) return { label: "Không đặt hạn", overdue: false, urgent: false };
  const target = new Date(deadline).getTime();
  if (Number.isNaN(target)) return { label: "Không đặt hạn", overdue: false, urgent: false };

  const diff = target - now;
  const overdue = diff <= 0;
  const absolute = Math.abs(diff);
  const hours = Math.floor(absolute / 3_600_000);
  const minutes = Math.floor((absolute % 3_600_000) / 60_000);
  const days = Math.floor(hours / 24);

  const span =
    days >= 1
      ? `${days} ngày ${hours % 24} giờ`
      : hours >= 1
        ? `${hours} giờ ${minutes} phút`
        : `${minutes} phút`;

  return {
    label: overdue ? `Quá hạn ${span}` : `Còn ${span}`,
    overdue,
    urgent: !overdue && absolute < 4 * 3_600_000,
  };
}

export const RISK_LABEL: Record<RiskScore, string> = {
  low: "Thấp",
  medium: "Trung bình",
  high: "Cao",
};

export const CATEGORY_LABEL: Record<string, string> = {
  chuyen_nham: "Chuyển nhầm",
  tien_chua_ve: "Tiền chưa về",
  tru_tien_hai_lan: "Trừ tiền hai lần",
  hoan_tien: "Hoàn tiền",
  other_problem: "Vấn đề khác",
};

export const CLASSIFICATION_LABEL: Record<string, string> = {
  trung_lap_ky_thuat: "Trùng lặp kỹ thuật",
  trung_lap_doi_tac: "Trùng lặp phía đối tác",
  loi_he_thong: "Lỗi hệ thống",
  giao_dich_hop_le: "Giao dịch hợp lệ",
  chuyen_nham_nguoi_nhan: "Chuyển nhầm người nhận",
  cho_doi_soat_ngan_hang: "Chờ đối soát ngân hàng",
  can_nhan_vien_xem_xet: "Cần nhân viên xem xét",
  nghi_van_gian_lan: "Nghi vấn gian lận",
};

export const OPTION_LABEL: Record<string, string> = {
  hoan_tien_giao_dich_trung: "Hoàn tiền giao dịch trùng",
  hoan_tien_toan_phan: "Hoàn tiền toàn phần",
  hoan_tien_mot_phan: "Hoàn tiền một phần",
  khong_hoan_tien: "Không hoàn tiền",
};

export const PROPOSAL_STATUS_LABEL: Record<ApprovalStatus, string> = {
  DRAFT: "Bản nháp",
  AWAITING_APPROVAL: "Chờ phê duyệt",
  AWAITING_SECOND_APPROVAL: "Chờ duyệt lần hai",
  APPROVED: "Đã phê duyệt",
  EXECUTING: "Đang chuyển tiền",
  EXECUTED: "Đã thực thi",
  REJECTED: "Đã từ chối",
  INVESTIGATING: "Đang điều tra bổ sung",
  EXECUTION_FAILED: "Thực thi thất bại",
};

/** Nhãn có thể đọc cho tên công cụ nội bộ của hệ điều tra tự động. */
export const TOOL_LABEL: Record<string, string> = {
  get_transaction_status: "Kiểm tra trạng thái giao dịch",
  get_transaction_history: "Đối chiếu lịch sử giao dịch",
  check_duplicate_transaction: "So khớp giao dịch trùng",
  check_partner_bank_status: "Kiểm tra ngân hàng đối tác",
  check_fraud_signal: "Kiểm tra tín hiệu an toàn",
  escalate_to_human: "Chuyển nhân viên chuyên trách",
  propose_resolution: "Lập phương án xử lý",
  request_human_approval: "Chuyển hồ sơ chờ phê duyệt",
};

const ACTION_LABEL: Record<string, string> = {
  CREATE_TICKET: "Tiếp nhận khiếu nại",
  STATE_TRANSITION: "Chuyển trạng thái xử lý",
  LOOKUP_POLICY: "Tra cứu căn cứ chính sách",
  APPROVE_PROPOSAL: "Phê duyệt đề xuất",
  REJECT_PROPOSAL: "Từ chối đề xuất",
  MODIFY_AMOUNT: "Điều chỉnh số tiền",
  REQUEST_MORE_INFO: "Yêu cầu bổ sung thông tin",
  EXECUTE_REFUND: "Thực thi hoàn tiền",
  APPEAL_PROPOSAL: "Đề nghị xem xét lại",
  SLA_ESCALATION: "Nâng cấp do quá hạn xử lý",
  // Hai bước dưới là ghi chép nội bộ của hệ điều tra. Cổng khách hàng lọc bỏ
  // chúng; nhật ký truy vết phía nhân viên vẫn giữ, nên cần câu chữ đọc được.
  decision_trace: "Ghi vết căn cứ quyết định",
  classification: "Kết luận phân loại",
};

/** Đổi `action` kỹ thuật thành câu chữ nghiệp vụ; tên tool được ưu tiên. */
export function describeAction(action: string, toolName?: string | null): string {
  if (toolName && TOOL_LABEL[toolName]) return TOOL_LABEL[toolName];
  if (action.startsWith("tool.")) {
    const tool = action.slice("tool.".length);
    return TOOL_LABEL[tool] ?? tool;
  }
  return ACTION_LABEL[action] ?? action;
}

/** Nhãn tác nhân trên nhật ký truy vết, dùng cho cả bộ lọc và hiển thị. */
export function actorKind(actor: string): "Khách hàng" | "Trợ lý AI" | "Nhân viên" | "Hệ thống" {
  if (actor === "AI_AGENT") return "Trợ lý AI";
  if (actor === "SYSTEM") return "Hệ thống";
  if (actor.startsWith("cus_") || actor === "CUSTOMER") return "Khách hàng";
  return "Nhân viên";
}

/**
 * Nhãn vai trò nhân viên.
 *
 * Hai trục quyền tách rời (ADR-006): `staff_l*` nói thẩm quyền duyệt tiền, còn
 * `workflow_*` nói quyền sửa quy trình. Gộp chung một bảng ở đây để khung cổng,
 * phiếu ký và bảng quyết định đọc cùng một câu chữ.
 */
export const ROLE_LABEL: Record<string, string> = {
  staff_l1: "duyệt cấp L1",
  staff_l2: "duyệt cấp L2",
  staff_l3: "duyệt cấp L3",
  staff_l4: "duyệt cấp L4",
  security_officer: "an ninh",
  workflow_editor: "soạn quy trình",
  workflow_admin: "quản trị quy trình",
};

export function roleLabel(role: string): string {
  return ROLE_LABEL[role] ?? role;
}

/** Nhãn trạng thái phiên bản quy trình và bản nháp tham số. */
export const WORKFLOW_STATUS_LABEL: Record<string, string> = {
  DRAFT: "Bản nháp",
  INVALID: "Không hợp lệ",
  VALIDATED: "Đã kiểm tra",
  DRY_RUN_DONE: "Đã chạy thử",
  AWAITING_SIGNATURES: "Chờ chữ ký",
  ACTIVE: "Đang chạy",
  ACTIVATED: "Đã kích hoạt",
  SUPERSEDED: "Đã bị thay thế",
  ARCHIVED: "Đã lưu trữ",
  REJECTED: "Đã từ chối",
};

export function workflowStatusLabel(status: string): string {
  return WORKFLOW_STATUS_LABEL[status] ?? status;
}

/** Nhãn cờ cảnh báo do bước chạy thử phát hiện. */
export const WORKFLOW_FLAG_LABEL: Record<string, string> = {
  hitl_removed: "bỏ mất bước người duyệt",
  amount_changed: "đổi số tiền hoàn",
  uncovered: "quy tắc đã sửa nhưng không ca nào chạm tới",
  error: "lỗi khi chạy thử",
  tier_lowered: "hạ cấp duyệt",
  newly_proposed: "phát sinh đề xuất hoàn tiền mới",
};

export function workflowFlagLabel(flag: string): string {
  return WORKFLOW_FLAG_LABEL[flag] ?? flag;
}

/** Nhãn quyết định trên chuỗi phê duyệt của một hồ sơ. */
export const DECISION_LABEL: Record<string, string> = {
  APPROVE: "Phê duyệt",
  APPROVED: "Phê duyệt",
  REJECT: "Từ chối",
  REJECTED: "Từ chối",
  MODIFY: "Điều chỉnh số tiền",
  MODIFY_AMOUNT: "Điều chỉnh số tiền",
  MORE_INFO: "Yêu cầu bổ sung",
  REQUEST_MORE_INFO: "Yêu cầu bổ sung",
};

export function decisionLabel(decision: string): string {
  return DECISION_LABEL[decision] ?? decision;
}

/** Nhãn cờ gian lận gắn trên đề xuất. */
export const FRAUD_FLAG_LABEL: Record<string, string> = {
  none: "Không",
  suspected: "Nghi vấn",
  velocity: "Bất thường về tần suất",
  confirmed: "Đã xác nhận gian lận",
};

export function fraudFlagLabel(flag: string | null | undefined): string {
  if (!flag) return "Không";
  return FRAUD_FLAG_LABEL[flag] ?? flag;
}

/** Nhãn nhóm trạng thái dùng trên tab của cả hai cổng. */
export const STATE_GROUP_LABEL: Record<string, string> = {
  dang_xu_ly: "Đang xử lý",
  can_xu_ly_tay: "Cần xử lý trực tiếp",
  da_giai_quyet: "Đã giải quyết",
};

/**
 * Nhãn ngắn cho từng trạng thái, dùng ở danh sách phía nhân viên.
 *
 * Khác với `state_label` mà backend trả cho khách hàng: đây là ngôn ngữ nội bộ,
 * đủ chính xác để nhân viên phân biệt các nhánh xử lý.
 */
export const STATE_LABEL_STAFF: Record<string, string> = {
  NEW: "Mới tiếp nhận",
  VERIFYING_IDENTITY: "Đang xác thực",
  INVESTIGATING: "Đang điều tra",
  PENDING_HUMAN_REVIEW: "Chờ chuyên viên phân loại",
  AWAITING_RECIPIENT: "Chờ người nhận phản hồi",
  RECIPIENT_ACCEPTED: "Đã đồng ý hoàn trả",
  RECIPIENT_REJECTED: "Người nhận từ chối",
  RECIPIENT_TIMEOUT: "Quá hạn phản hồi",
  RETURN_PROCESSING: "Đang hoàn trả",
  RETURN_COMPLETED: "Đã hoàn trả",
  RETURN_FAILED: "Cần đối chiếu hoàn trả",
  RETURN_PARTNER: "Tra soát hoàn trả với đối tác",
  NO_ACTION_NEEDED: "Không phát sinh hoàn tiền",
  AWAITING_PARTNER: "Chờ đối soát ngân hàng",
  AWAITING_MERCHANT: "Chờ đơn vị bán hàng xác minh",
  PROPOSED: "Đã lập đề xuất",
  PENDING_APPROVAL: "Chờ phê duyệt",
  ESCALATED_TIER: "Đã nâng cấp duyệt",
  ESCALATED_SLA: "Quá hạn SLA",
  ESCALATED_FRAUD: "Nghi vấn gian lận",
  APPROVED: "Đã phê duyệt",
  EXECUTING: "Đang chuyển tiền",
  EXECUTION_FAILED: "Chuyển tiền thất bại",
  REJECTED: "Đã từ chối",
  EXECUTED: "Đã hoàn tiền",
  CLOSED: "Đã đóng",
};

export function staffStateLabel(state: string): string {
  return STATE_LABEL_STAFF[state] ?? state;
}

/** Tông màu cho trạng thái; chữ vẫn mang đủ thông tin nếu không phân biệt được màu. */
export function stateTone(state: string): "success" | "danger" | "warning" | "info" | "neutral" {
  if (state === "EXECUTED") return "success";
  if (state === "REJECTED" || state === "EXECUTION_FAILED" || state === "ESCALATED_FRAUD") {
    return "danger";
  }
  if (state.startsWith("ESCALATED") || state.startsWith("AWAITING") || state === "PENDING_HUMAN_REVIEW") {
    return "warning";
  }
  if (state === "CLOSED" || state === "NO_ACTION_NEEDED") return "neutral";
  return "info";
}

export const REASON_LABEL: Record<string, string> = {
  wrong_recipient_number: "Nhập sai số tài khoản người nhận",
  wrong_person: "Chuyển nhầm người",
  suspected_scam: "Nghi ngờ bị lừa đảo",
  recipient_not_received: "Người nhận chưa nhận được tiền",
  failed_but_deducted: "Giao dịch thất bại nhưng đã trừ tiền",
  processing_too_long: "Giao dịch xử lý quá lâu",
  trung_2_lan_cung_don: "Bị trừ tiền 2 lần cho cùng 1 đơn hàng",
  charged_but_order_missing: "Đã trừ tiền nhưng không có đơn hàng",
  service_not_provided: "Dịch vụ chưa được cung cấp",
  cancelled_before_service: "Đã hủy trước khi dùng dịch vụ",
  third_party_failure: "Lỗi từ đơn vị thứ ba",
  other: "Lý do khác",
  khac: "Lý do khác",
};

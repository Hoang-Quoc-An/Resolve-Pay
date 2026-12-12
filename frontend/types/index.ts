export type BackendState = "checking" | "online" | "offline";

export type StaffTier = "L1" | "L2" | "L3" | "L4";

export interface CustomerSession {
  customerId: string;
  sessionToken: string;
  expiresAt: string;
  accountId: string;
  phoneNumber: string;
  /** Tùy chọn: phiên đã lưu từ trước bản này không có trường nào, và backend
   *  cũng có thể không tra được tên. Giao diện lùi về số điện thoại khi thiếu. */
  fullName?: string | null;
}

export interface StaffSession {
  approverId: string;
  fullName: string;
  role: string;
  tier: StaffTier;
  roleLevel: number;
  sessionToken: string;
  expiresAt: string;
}

export type ComplaintCategory =
  | "chuyen_nham"
  | "tien_chua_ve"
  | "tru_tien_hai_lan"
  | "hoan_tien"
  | "other_problem";

export type ApprovalStatus =
  | "DRAFT"
  | "AWAITING_APPROVAL"
  | "AWAITING_SECOND_APPROVAL"
  | "APPROVED"
  | "EXECUTING"
  | "EXECUTED"
  | "REJECTED"
  | "INVESTIGATING"
  | "EXECUTION_FAILED";

export type RiskScore = "low" | "medium" | "high";

export interface Transaction {
  txId: string;
  amount: number;
  createdAt: string;
  createdAtIso: string;
  status: "Thành công" | "Đang xử lý" | "Thất bại";
}

export interface ComplaintDraft {
  category: ComplaintCategory;
  transaction: Transaction;
  reasonCode: string;
  note: string;
  attachments: string[];
  merchantType?: string;
  serviceDelivered?: boolean;
}

/**
 * Một bước trên dòng thời gian khách hàng thấy.
 *
 * Cố ý không có `summary`: backend không gửi mô tả kỹ thuật ra cổng khách nữa
 * (xem `_CUSTOMER_VISIBLE_ACTIONS` trong `src/api/tickets.py`), câu chữ cho
 * khách nằm ở `CUSTOMER_STEPS` phía giao diện.
 */
export interface TimelineEvent {
  timestamp: string;
  action: string;
  toolName?: string | null;
}

export interface TicketSnapshot {
  slaDeadline?: string | null;
  ticketId: string;
  customerId: string;
  category: ComplaintCategory;
  classification: string | null;
  state: string;
  stateLabel?: string;
  clauseCode?: string;
  citation?: string;
  appealCount: number;
  evidence: string[];
  timeline: TimelineEvent[];
  proposalId: string | null;
  responseMessage: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ProposalSnapshot {
  proposalId: string;
  ticketId: string;
  amount: number;
  option: string;
  riskScore: RiskScore;
  fraudFlag: string;
  clauseCode: string | null;
  recommendedTier: StaffTier;
  slaDeadline: string | null;
  status: ApprovalStatus;
  evidence: string[];
  createdAt: string;
  supersededProposalId: string | null;
}

export interface QueueItem {
  proposalId: string;
  ticketId: string;
  amount: number;
  riskScore: RiskScore;
  recommendedTier: StaffTier;
  status: ApprovalStatus;
  canApprove: boolean;
  slaDeadline: string | null;
  createdAt: string;
  customerId: string | null;
  category: string | null;
  classification: string | null;
  ticketState: string | null;
  option: string | null;
  fraudFlag: string | null;
}

export interface RiskFactor {
  level: "low" | "medium" | "high";
  label: string;
  detail: string;
}

export interface ApprovalChainEntry {
  approvalId: string;
  proposalId: string;
  tier: string;
  approverId: string;
  decision: string;
  note: string | null;
  amountBefore: number | null;
  amountAfter: number | null;
  decidedAt: string;
}

export interface CaseDetail {
  routingHistory?: Array<{
    id: number;
    kind: "initial" | "amount_changed" | "sla" | "appeal";
    tier: StaffTier;
    reasons: string[];
  }>;
  proposal: ProposalSnapshot;
  ticket: {
    ticketId: string;
    customerId: string | null;
    category: string | null;
    reasonCode: string | null;
    classification: string | null;
    state: string | null;
    note: string | null;
    evidence: string[];
    createdAt: string | null;
  };
  policy: {
    clauseCode: string | null;
    sourceRef?: string | null;
    citationInternal: string | null;
    citationCustomer: string | null;
  };
  riskFactors: RiskFactor[];
  approvalChain: ApprovalChainEntry[];
  timeline: AuditEntry[];
}

export interface AuditEntry {
  logId: string;
  ticketId: string;
  actor: string;
  action: string;
  inputHash: string;
  outputSummary: string;
  approvalId: string | null;
  timestamp: string;
}

/** Kết quả chạy thử engine điều tra (S10 — nội bộ, ẩn sau cờ môi trường). */
export interface DryRunResult {
  classification: string | null;
  evidence: string[];
  clauseCode: string | null;
  state: string;
  toolCalls: Array<{ timestamp: string; toolName: string; outputSummary: string }>;
  details: {
    matchedTxId: string | null;
    duplicateAmount: number | null;
    timeGapSeconds: number | null;
    source: string | null;
  } | null;
  /** Bản workflow đã chạy và rule đã khớp — trả lời "vì dòng nào", không chỉ "ra gì". */
  workflowVersionId: string | null;
  workflowSemver: string | null;
  ruleId: string | null;
}

/** Một bản workflow chọn được ở ô chọn version của màn S10. */
export interface WorkflowVersionSummary {
  versionId: string;
  semver: string;
  status: string;
  ruleCount: number;
}

export type StateGroup = "dang_xu_ly" | "can_xu_ly_tay" | "da_giai_quyet";

/** Một dòng trong danh sách khiếu nại, dùng chung cho cả hai cổng. */
export interface ComplaintListItem {
  returnReason?: string | null;
  partnerReference?: string | null;
  ticketId: string;
  customerId: string;
  customerName: string | null;
  customerPhone: string | null;
  txId: string | null;
  category: string | null;
  reasonCode: string | null;
  classification: string | null;
  state: string;
  stateGroup: StateGroup;
  stateLabel: string;
  clauseCode: string | null;
  appealCount: number;
  slaDeadline: string | null;
  createdAt: string;
  updatedAt: string;
  proposalId: string | null;
  amount: number | null;
  recommendedTier: StaffTier | null;
  proposalStatus: ApprovalStatus | null;
}

/** Transcript gốc là bằng chứng; dùng ở case detail R3. */
export interface ConversationMessage {
  messageId: string;
  role: "customer" | "agent" | "system";
  body: string;
  createdAt: string;
  ticketState: string | null;
}

export interface ConversationTranscript {
  conversationId: string;
  ticketId: string | null;
  phase: "OPEN" | "LOCKED" | "ENDED";
  lockedReason: string | null;
  messages: ConversationMessage[];
}

/** Tiện ích đọc do AI sinh một lần khi thread khóa — không phải bằng chứng. */
export interface ConversationSummary {
  conversationId: string;
  body: string;
  messageCount: number;
  createdAt: string;
}

export type ManualReviewAction =
  | "reclassify"
  | "no_action"
  | "escalate_fraud"
  | "retry_execution"
  | "close";

// ==========================================
// WORKFLOW & PARAM TYPES (Role 3 v2)
// ==========================================

export type WorkflowVersionStatus =
  | "DRAFT"
  | "INVALID"
  | "VALIDATED"
  | "DRY_RUN_DONE"
  | "AWAITING_SIGNATURES"
  | "ACTIVE"
  | "SUPERSEDED"
  | "ARCHIVED";

export type WorkflowBlockingFlag =
  | "hitl_removed"
  | "amount_changed"
  | "uncovered"
  | "error"
  | "tier_lowered"
  | "newly_proposed";

export interface WorkflowSignature {
  signatureId: string;
  requestId?: string;
  approverId: string;
  role: string;
  note: string | null;
  signedAt: string;
}

export interface WorkflowChangeRequest {
  requestId: string;
  versionId: string;
  submittedBy: string;
  submittedAt: string;
  summary: string;
  naturalLanguageInput?: string | null;
  status: "AWAITING_SIGNATURES" | "ACTIVATED" | "REJECTED";
  decidedAt?: string | null;
}

export interface WorkflowDryRunReport {
  totalTestCases: number;
  changedDecisionsCount: number;
  blockingFlags: string[];
  warningFlags: string[];
  diffMetrics?: {
    hitlRateBefore: number;
    hitlRateAfter: number;
    payoutDelta: number;
  };
}

export interface WorkflowVersion {
  versionId: string;
  workflowId: string;
  version: number;
  status: WorkflowVersionStatus;
  authoredBy: string;
  paramVersionId?: string | null;
  contentHash?: string | null;
  sourceYaml?: string | null;
  createdAt?: string | null;
  activatedAt?: string | null;
  changeRequest?: WorkflowChangeRequest | null;
  signatures: WorkflowSignature[];
  dryRunReport?: WorkflowDryRunReport | null;
}

export interface TierLimitConfig {
  max_amount: number | null;
  requires_risk_score?: string[];
  dual_approval?: boolean;
  note_required?: boolean;
}

export interface WorkflowParamsPayload {
  tier_limits: {
    L1: TierLimitConfig;
    L2: TierLimitConfig;
    L3: TierLimitConfig;
    L4: TierLimitConfig;
  };
  approval_sla_business_hours: {
    L1: number;
    L2: number;
    L3: number;
    L4: number;
  };
  duplicate_window_seconds: number;
  velocity_threshold: number;
  velocity_lookback_days: number;
}

export interface WorkflowParamVersion {
  paramVersionId: string;
  version: number;
  status: "DRAFT" | "ACTIVE" | "SUPERSEDED";
  params: WorkflowParamsPayload;
  createdBy?: string | null;
  createdAt?: string | null;
  activatedAt?: string | null;
}


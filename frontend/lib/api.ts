import type {
  ApprovalStatus,
  AuditEntry,
  CaseDetail,
  ComplaintCategory,
  ComplaintDraft,
  ComplaintListItem,
  ConversationSummary,
  ConversationTranscript,
  CustomerSession,
  DryRunResult,
  ManualReviewAction,
  ProposalSnapshot,
  QueueItem,
  RiskFactor,
  StaffSession,
  StaffTier,
  StateGroup,
  TicketSnapshot,
  Transaction,
  WorkflowVersionSummary,
  WorkflowChangeRequest,
  WorkflowDryRunReport,
  WorkflowParamVersion,
  WorkflowVersion,
} from "../types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly errorCode?: string,
    /** Thân lỗi đã phân tích. Validator trả `findings` gắn với từng `rule_id`,
     *  và màn W2 cần nó để tô đúng dòng thay vì báo chung chung. */
    public readonly detail?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Thông điệp tiếng Việt cho các mã lỗi backend mà người dùng có thể gặp. */
const ERROR_MESSAGES: Record<string, string> = {
  SESSION_EXPIRED: "Phiên đăng nhập đã hết hạn. Vui lòng xác thực lại.",
  INVALID_CUSTOMER: "Số điện thoại chưa có ví dùng thử.",
  INVALID_OTP: "Mã xác thực không đúng. Vui lòng kiểm tra lại.",
  TOO_MANY_ATTEMPTS: "Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau 30 phút.",
  NOT_OWNER: "Giao dịch này không thuộc tài khoản của bạn.",
  DUPLICATE_TICKET: "Bạn đã có một khiếu nại đang xử lý cho giao dịch này.",
  OUT_OF_CLAIM_WINDOW: "Giao dịch đã quá thời hạn khiếu nại 60 ngày.",
  INVALID_REASON_CODE: "Lý do khiếu nại không hợp lệ với loại đã chọn.",
  MISSING_REFUND_CONTEXT: "Vui lòng chọn loại đơn vị bán hàng và tình trạng dịch vụ.",
  APPEAL_LIMIT_REACHED: "Bạn đã dùng hết lượt đề nghị xem xét lại cho khiếu nại này.",
  INVALID_STAFF_CREDENTIALS: "Mã nhân viên hoặc mật khẩu không đúng.",
  UNKNOWN_APPROVER: "Mã nhân viên không tồn tại trong hệ thống phê duyệt.",
  UNAUTHORIZED_APPROVER: "Phiên nhân viên đã hết hạn. Vui lòng đăng nhập lại.",
  INSUFFICIENT_ROLE: "Hồ sơ này vượt thẩm quyền phê duyệt của bạn.",
  ALREADY_PROCESSING: "Khiếu nại này đã bắt đầu được xử lý.",
  NOTE_REQUIRED: "Ghi chú là bắt buộc với hồ sơ cấp L3 và L4 hoặc khi từ chối.",
  PROPOSAL_NOT_PENDING: "Hồ sơ đã có quyết định, không thể thao tác tiếp.",
  CANNOT_APPROVE_OWN_VERSION: "Bạn là người soạn hoặc trình phiên bản này nên không thể tự ký duyệt.",
  INSUFFICIENT_SIGNATURES: "Cần tối thiểu 2 chữ ký từ 2 người khác nhau để kích hoạt.",
  MISSING_L4_SIGNATURE: "Cần tối thiểu 1 chữ ký của nhân viên cấp L4 để kích hoạt.",
  SIGNATURE_ALREADY_GIVEN: "Bạn đã ký duyệt phiếu đề nghị thay đổi này rồi.",
  BLOCKING_FLAGS_PRESENT: "Không thể trình duyệt hoặc kích hoạt vì còn cờ đỏ chặn.",
  TARGET_VERSION_NEVER_ACTIVE: "Chỉ có thể khôi phục về phiên bản đã từng chạy chính thức.",
  WORKFLOW_VERSION_NOT_FOUND: "Không tìm thấy phiên bản quy trình.",
  INVALID_PARAM_PAYLOAD: "Tham số không hợp lệ: các hạn mức L1-L4 phải tăng đơn điệu và không được có khoảng hở.",
  INSUFFICIENT_BALANCE: "Số dư ví không đủ để thực hiện giao dịch.",
  ACCOUNT_LOCKED: "Tài khoản đang bị khóa.",
  DUPLICATE_INTENT: "Yêu cầu này đã được gửi trước đó.",
  SCENARIO_NOT_ALLOWED: "Kịch bản mô phỏng hiện không được bật.",
  MERCHANT_NOT_FOUND: "Không tìm thấy đơn vị cung cấp đã chọn.",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "Không kết nối được tới máy chủ. Vui lòng thử lại.");
  }

  if (!response.ok) {
    const body = await response.text();
    let message = body || response.statusText;
    let errorCode: string | undefined;
    let detail: Record<string, unknown> | undefined;
    try {
      const parsed = JSON.parse(body) as {
        detail?: string | (Record<string, unknown> & { message?: string; error_code?: string });
      };
      if (typeof parsed.detail === "string") {
        errorCode = parsed.detail;
        message = parsed.detail;
      } else if (parsed.detail) {
        errorCode = parsed.detail.error_code;
        message = parsed.detail.message || parsed.detail.error_code || message;
        detail = parsed.detail;
      }
    } catch {
      /* Giữ nguyên phần thân khi backend không trả JSON. */
    }
    throw new ApiError(response.status, (errorCode && ERROR_MESSAGES[errorCode]) || message, errorCode, detail);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const bearer = (token: string) => ({ Authorization: `Bearer ${token}` });

// ---------------------------------------------------------------- health

export async function checkBackend(): Promise<boolean> {
  try {
    const health = await request<{ status: string }>("/health");
    return health.status === "ok";
  } catch {
    return false;
  }
}

// -------------------------------------------------------- customer portal

export async function verifyOtp(phoneNumber: string, otp: string): Promise<CustomerSession> {
  const auth = await request<{
    authenticated_user_id: string;
    session_token: string;
    expires_at: string;
    full_name?: string | null;
  }>("/api/v1/auth/verify", {
    method: "POST",
    body: JSON.stringify({ phone_number: phoneNumber, otp }),
  });
  return {
    customerId: auth.authenticated_user_id,
    sessionToken: auth.session_token,
    expiresAt: auth.expires_at,
    accountId: `acc_${auth.authenticated_user_id.replace(/^cus_/, "")}`,
    phoneNumber,
    fullName: auth.full_name ?? null,
  };
}

const TX_STATUS: Record<string, Transaction["status"]> = {
  SUCCESS: "Thành công",
  PROCESSING: "Đang xử lý",
  FAILED: "Thất bại",
};

/**
 * Lịch sử giao dịch dùng cho ô chọn ở bước 2 của form khiếu nại.
 *
 * Mặc định của backend là 10 bản ghi — đủ cho một danh sách "gần đây", nhưng
 * quá ít để khách tìm lại một giao dịch cũ cần khiếu nại. Xin đúng trần
 * `MAX_LIMIT` của endpoint (100) để bộ lọc theo ngày có dữ liệu mà lọc.
 */
export async function getRecentTransactions(
  accountId: string,
  sessionToken: string,
  limit = 100,
): Promise<Transaction[]> {
  const response = await request<{
    transactions: Array<{ tx_id: string; amount: number; created_at: string; status: string }>;
  }>(`/api/v1/accounts/${accountId}/recent-transactions?limit=${limit}`, {
    headers: bearer(sessionToken),
  });

  return response.transactions.map((item) => ({
    txId: item.tx_id,
    amount: item.amount,
    createdAtIso: item.created_at,
    createdAt: new Date(item.created_at).toLocaleString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }),
    status: TX_STATUS[item.status] ?? "Đang xử lý",
  }));
}

export type WalletTransaction = {
  txId: string;
  amount: number;
  status: string;
  createdAt: string;
  counterpartyId: string | null;
  merchantId: string | null;
  referenceCode: string | null;
  moneyDeducted: boolean;
};

export async function getWallet(sessionToken: string) {
  return request<{ account_id: string; balance: number; status: string }>("/api/v1/wallet", {
    headers: bearer(sessionToken),
  });
}

export async function getWalletTransactions(sessionToken: string): Promise<WalletTransaction[]> {
  const response = await request<{ transactions: Array<{ tx_id: string; amount: number; status: string; created_at: string; counterparty_id: string | null; merchant_id: string | null; reference_code: string | null; money_deducted: boolean }> }>("/api/v1/wallet/transactions", { headers: bearer(sessionToken) });
  return response.transactions.map((item) => ({
    txId: item.tx_id, amount: item.amount, status: item.status, createdAt: item.created_at,
    counterpartyId: item.counterparty_id, merchantId: item.merchant_id, referenceCode: item.reference_code,
    moneyDeducted: item.money_deducted,
  }));
}

export function createTransfer(
  input: { idempotencyKey: string; recipient: string; amount: number; scenario?: string }, sessionToken: string,
) {
  return request<{ intent_id: string; tx_id: string; status: string }>("/api/v1/transfers", {
    method: "POST", headers: bearer(sessionToken),
    body: JSON.stringify({ idempotency_key: input.idempotencyKey, recipient: input.recipient, amount: input.amount, scenario: input.scenario }),
  });
}

export function createPayment(
  input: { idempotencyKey: string; merchantId: string; referenceCode: string; amount: number; scenario?: string }, sessionToken: string,
) {
  return request<{ intent_id: string; tx_id: string; status: string; transaction_ids: string[] }>("/api/v1/payments", {
    method: "POST", headers: bearer(sessionToken),
    body: JSON.stringify({ idempotency_key: input.idempotencyKey, merchant_id: input.merchantId, reference_code: input.referenceCode, amount: input.amount, scenario: input.scenario }),
  });
}

export function createComplaint(draft: ComplaintDraft, sessionToken: string) {
  return request<{ ticket_id: string; state: string }>("/api/v1/complaints", {
    method: "POST",
    headers: bearer(sessionToken),
    body: JSON.stringify({
      category: draft.category,
      reason_code: draft.reasonCode,
      tx_id: draft.transaction.txId,
      note: draft.note,
      attachment: draft.attachments,
      merchant_type: draft.merchantType,
      service_delivered: draft.serviceDelivered,
    }),
  });
}

export function dispatchTicket(ticketId: string) {
  return request<{ ticket_id: string; state: string }>("/api/v1/tickets", {
    method: "POST",
    body: JSON.stringify({ ticket_id: ticketId }),
  });
}

type ApiTicket = {
  ticket_id: string;
  customer_id: string;
  category: TicketSnapshot["category"];
  classification: string | null;
  state: string;
  state_label?: string;
  clause_code?: string;
  citation?: string;
  appeal_count?: number;
  evidence: string[];
  timeline: Array<{ timestamp: string; action: string; tool_name?: string | null }>;
  proposal_id: string | null;
  sla_deadline?: string | null;
  response_message: string | null;
  created_at: string;
  updated_at: string;
};

export async function getTicket(ticketId: string, sessionToken: string): Promise<TicketSnapshot> {
  const ticket = await request<ApiTicket>(`/api/v1/tickets/${ticketId}`, {
    headers: bearer(sessionToken),
  });
  return {
    ticketId: ticket.ticket_id,
    customerId: ticket.customer_id,
    category: ticket.category,
    classification: ticket.classification,
    state: ticket.state,
    stateLabel: ticket.state_label,
    clauseCode: ticket.clause_code,
    citation: ticket.citation,
    appealCount: ticket.appeal_count ?? 0,
    evidence: ticket.evidence ?? [],
    timeline: (ticket.timeline ?? []).map((event) => ({
      timestamp: event.timestamp,
      action: event.action,
      toolName: event.tool_name ?? null,
    })),
    proposalId: ticket.proposal_id,
    slaDeadline: ticket.sla_deadline ?? null,
    responseMessage: ticket.response_message,
    createdAt: ticket.created_at,
    updatedAt: ticket.updated_at,
  };
}

export function submitAppeal(ticketId: string, sessionToken: string) {
  return request<{
    message: string;
    ticket_id: string;
    state: string;
    new_proposal_id: string;
    recommended_tier: string;
  }>(`/api/v1/tickets/${ticketId}/appeal`, { method: "POST", headers: bearer(sessionToken) });
}

// ------------------------------------------------------------ proposals

type ApiProposal = {
  proposal_id: string;
  ticket_id: string;
  amount: number;
  option: string;
  risk_score: ProposalSnapshot["riskScore"];
  fraud_flag?: string;
  clause_code?: string | null;
  recommended_tier: StaffTier | null;
  sla_deadline?: string | null;
  status: ApprovalStatus;
  evidence: string[];
  created_at?: string;
  superseded_proposal_id?: string | null;
};

function toProposal(proposal: ApiProposal): ProposalSnapshot {
  return {
    proposalId: proposal.proposal_id,
    ticketId: proposal.ticket_id,
    amount: proposal.amount,
    option: proposal.option,
    riskScore: proposal.risk_score,
    fraudFlag: proposal.fraud_flag ?? "none",
    clauseCode: proposal.clause_code ?? null,
    recommendedTier: proposal.recommended_tier ?? "L3",
    slaDeadline: proposal.sla_deadline ?? null,
    status: proposal.status,
    evidence: proposal.evidence ?? [],
    createdAt: proposal.created_at ?? "",
    supersededProposalId: proposal.superseded_proposal_id ?? null,
  };
}

export async function getTicketProposal(ticketId: string): Promise<ProposalSnapshot> {
  return toProposal(await request<ApiProposal>(`/api/v1/tickets/${ticketId}/proposal`));
}

// ----------------------------------------------------------- staff portal

export async function staffLogin(approverId: string, passcode: string): Promise<StaffSession> {
  const response = await request<{
    profile: {
      approver_id: string;
      full_name: string;
      role: string;
      tier: StaffTier;
      role_level: number;
    };
    session_token: string;
    expires_at: string;
  }>("/api/v1/auth/staff/login", {
    method: "POST",
    body: JSON.stringify({ approver_id: approverId, passcode }),
  });

  return {
    approverId: response.profile.approver_id,
    fullName: response.profile.full_name,
    role: response.profile.role,
    tier: response.profile.tier,
    roleLevel: response.profile.role_level,
    sessionToken: response.session_token,
    expiresAt: response.expires_at,
  };
}

type ApiQueueItem = {
  proposal_id: string;
  ticket_id: string;
  amount: number;
  risk_score: QueueItem["riskScore"];
  recommended_tier: StaffTier;
  status: ApprovalStatus;
  can_approve: boolean;
  sla_deadline: string | null;
  created_at: string;
  customer_id: string | null;
  category: string | null;
  classification: string | null;
  ticket_state: string | null;
  option: string | null;
  fraud_flag: string | null;
};

function toQueueItem(item: ApiQueueItem): QueueItem {
  return {
    proposalId: item.proposal_id,
    ticketId: item.ticket_id,
    amount: item.amount,
    riskScore: item.risk_score,
    recommendedTier: item.recommended_tier,
    status: item.status,
    canApprove: item.can_approve,
    slaDeadline: item.sla_deadline,
    createdAt: item.created_at,
    customerId: item.customer_id,
    category: item.category,
    classification: item.classification,
    ticketState: item.ticket_state,
    option: item.option,
    fraudFlag: item.fraud_flag,
  };
}

export async function getApprovalQueue(tier: StaffTier, sessionToken: string): Promise<QueueItem[]> {
  const response = await request<{ proposals: ApiQueueItem[] }>(
    `/api/v1/approval-queue?tier=${tier}`,
    { headers: bearer(sessionToken) },
  );
  return response.proposals.map(toQueueItem);
}

export async function getManualReviewQueue(sessionToken: string): Promise<QueueItem[]> {
  const response = await request<{ proposals: ApiQueueItem[] }>(
    "/api/v1/approval-queue/manual-review",
    { headers: bearer(sessionToken) },
  );
  return response.proposals.map(toQueueItem);
}

type ApiCaseDetail = {
  routing_history?: CaseDetail["routingHistory"];
  proposal: ApiProposal;
  ticket: {
    ticket_id: string;
    customer_id: string | null;
    category: string | null;
    reason_code: string | null;
    classification: string | null;
    state: string | null;
    note: string | null;
    evidence: string[];
    created_at: string | null;
  };
  policy: {
    clause_code: string | null;
    citation_internal: string | null;
    citation_customer: string | null;
  };
  risk_factors: RiskFactor[];
  approval_chain: Array<{
    approval_id: string;
    proposal_id: string;
    tier: string;
    approver_id: string;
    decision: string;
    note: string | null;
    amount_before: number | null;
    amount_after: number | null;
    decided_at: string;
  }>;
  timeline: Array<{
    log_id: string;
    ticket_id: string;
    actor: string;
    action: string;
    input_hash: string;
    output_summary: string;
    approval_id: string | null;
    timestamp: string;
  }>;
};

export async function getCaseDetail(proposalId: string, sessionToken: string): Promise<CaseDetail> {
  const detail = await request<ApiCaseDetail>(`/api/v1/proposals/${proposalId}/case`, {
    headers: bearer(sessionToken),
  });
  return {
    proposal: toProposal(detail.proposal),
    routingHistory: detail.routing_history ?? [],
    ticket: {
      ticketId: detail.ticket.ticket_id,
      customerId: detail.ticket.customer_id,
      category: detail.ticket.category,
      reasonCode: detail.ticket.reason_code,
      classification: detail.ticket.classification,
      state: detail.ticket.state,
      note: detail.ticket.note,
      evidence: detail.ticket.evidence ?? [],
      createdAt: detail.ticket.created_at,
    },
    policy: {
      clauseCode: detail.policy.clause_code,
      citationInternal: detail.policy.citation_internal,
      citationCustomer: detail.policy.citation_customer,
    },
    riskFactors: detail.risk_factors ?? [],
    approvalChain: (detail.approval_chain ?? []).map((entry) => ({
      approvalId: entry.approval_id,
      proposalId: entry.proposal_id,
      tier: entry.tier,
      approverId: entry.approver_id,
      decision: entry.decision,
      note: entry.note,
      amountBefore: entry.amount_before,
      amountAfter: entry.amount_after,
      decidedAt: entry.decided_at,
    })),
    timeline: (detail.timeline ?? []).map(toAuditEntry),
  };
}

type Decision = { proposal_id: string; status: ApprovalStatus; approval_id?: string | null };

export function approveProposal(proposalId: string, session: StaffSession, note: string) {
  return request<Decision>(`/api/v1/proposals/${proposalId}/approve`, {
    method: "POST",
    headers: bearer(session.sessionToken),
    body: JSON.stringify({ approver_id: session.approverId, note }),
  });
}

export function rejectProposal(proposalId: string, session: StaffSession, reason: string) {
  return request<Decision>(`/api/v1/proposals/${proposalId}/reject`, {
    method: "POST",
    headers: bearer(session.sessionToken),
    body: JSON.stringify({ approver_id: session.approverId, reason }),
  });
}

export function requestMoreInfo(proposalId: string, session: StaffSession, reason: string) {
  return request<Decision>(`/api/v1/proposals/${proposalId}/request-info`, {
    method: "POST",
    headers: bearer(session.sessionToken),
    body: JSON.stringify({ approver_id: session.approverId, reason }),
  });
}

export function modifyProposalAmount(
  proposalId: string,
  session: StaffSession,
  newAmount: number,
  note: string,
) {
  return request<Decision & { new_amount: number }>(
    `/api/v1/proposals/${proposalId}/modify-amount`,
    {
      method: "POST",
      headers: bearer(session.sessionToken),
      body: JSON.stringify({ approver_id: session.approverId, new_amount: newAmount, note }),
    },
  );
}

// ----------------------------------------------------------------- audit

function toAuditEntry(log: {
  log_id: string;
  ticket_id?: string;
  actor: string;
  action: string;
  input_hash: string;
  output_summary: string;
  approval_id?: string | null;
  timestamp: string;
}): AuditEntry {
  return {
    logId: log.log_id,
    ticketId: log.ticket_id ?? "",
    actor: log.actor,
    action: log.action,
    inputHash: log.input_hash,
    outputSummary: log.output_summary,
    approvalId: log.approval_id ?? null,
    timestamp: log.timestamp,
  };
}

export async function getTicketAudit(
  ticketId: string,
  sessionToken: string,
): Promise<{ ticketId: string; totalEvents: number; entries: AuditEntry[] }> {
  const response = await request<{
    ticket_id: string;
    total_events: number;
    audit_trail: Parameters<typeof toAuditEntry>[0][];
  }>(`/api/v1/tickets/${ticketId}/audit`, { headers: bearer(sessionToken) });

  return {
    ticketId: response.ticket_id,
    totalEvents: response.total_events,
    entries: (response.audit_trail ?? []).map(toAuditEntry),
  };
}

// ------------------------------------------- danh sách khiếu nại

type ApiComplaintRow = {
  return_reason?: string | null;
  partner_reference?: string | null;
  ticket_id: string;
  customer_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tx_id: string | null;
  category: string | null;
  reason_code: string | null;
  classification: string | null;
  state: string;
  state_group: StateGroup;
  state_label: string;
  clause_code: string | null;
  appeal_count: number;
  sla_deadline: string | null;
  created_at: string;
  updated_at: string;
  proposal_id: string | null;
  amount: number | null;
  recommended_tier: StaffTier | null;
  proposal_status: ApprovalStatus | null;
};

function toComplaintRow(row: ApiComplaintRow): ComplaintListItem {
  return {
    ticketId: row.ticket_id,
    returnReason: row.return_reason,
    partnerReference: row.partner_reference,
    customerId: row.customer_id,
    customerName: row.customer_name,
    customerPhone: row.customer_phone,
    txId: row.tx_id,
    category: row.category,
    reasonCode: row.reason_code,
    classification: row.classification,
    state: row.state,
    stateGroup: row.state_group,
    stateLabel: row.state_label,
    clauseCode: row.clause_code,
    appealCount: row.appeal_count ?? 0,
    slaDeadline: row.sla_deadline,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    proposalId: row.proposal_id,
    amount: row.amount,
    recommendedTier: row.recommended_tier,
    proposalStatus: row.proposal_status,
  };
}

/** Lịch sử khiếu nại của chính khách hàng đang đăng nhập. */
export async function getMyComplaints(sessionToken: string): Promise<ComplaintListItem[]> {
  const response = await request<{ complaints: ApiComplaintRow[] }>("/api/v1/me/complaints", {
    headers: bearer(sessionToken),
  });
  return (response.complaints ?? []).map(toComplaintRow);
}

export interface StaffComplaintPage {
  complaints: ComplaintListItem[];
  counts: Record<StateGroup, number>;
  canSeeFraudCases: boolean;
}

/** Toàn bộ khiếu nại trong hệ thống, kể cả ca không sinh đề xuất hoàn tiền. */
export async function getStaffComplaints(
  sessionToken: string,
  options: { group?: StateGroup; search?: string } = {},
): Promise<StaffComplaintPage> {
  const params = new URLSearchParams();
  if (options.group) params.set("group", options.group);
  if (options.search?.trim()) params.set("search", options.search.trim());
  const query = params.toString();

  const response = await request<{
    complaints: ApiComplaintRow[];
    counts: Record<StateGroup, number>;
    can_see_fraud_cases: boolean;
  }>(`/api/v1/staff/complaints${query ? `?${query}` : ""}`, { headers: bearer(sessionToken) });

  return {
    complaints: (response.complaints ?? []).map(toComplaintRow),
    counts: response.counts,
    canSeeFraudCases: response.can_see_fraud_cases,
  };
}

// ---------------------------------------------------- R3 · hồ sơ hội thoại

export async function getTicketConversation(
  ticketId: string,
  sessionToken: string,
): Promise<ConversationTranscript> {
  const data = await request<{
    conversation_id: string;
    ticket_id: string | null;
    phase: "OPEN" | "LOCKED" | "ENDED";
    locked_reason: string | null;
    messages: Array<{
      message_id: string;
      role: "customer" | "agent" | "system";
      body: string;
      created_at: string;
      ticket_state: string | null;
    }>;
  }>(`/api/v1/tickets/${ticketId}/conversation`, { headers: bearer(sessionToken) });
  return {
    conversationId: data.conversation_id,
    ticketId: data.ticket_id,
    phase: data.phase,
    lockedReason: data.locked_reason,
    messages: (data.messages ?? []).map((message) => ({
      messageId: message.message_id,
      role: message.role,
      body: message.body,
      createdAt: message.created_at,
      ticketState: message.ticket_state,
    })),
  };
}

export async function getConversationSummary(
  conversationId: string,
  sessionToken: string,
): Promise<ConversationSummary> {
  const data = await request<{
    conversation_id: string;
    body: string;
    message_count: number;
    created_at: string;
  }>(`/api/v1/conversations/${conversationId}/summary`, {
    method: "POST",
    headers: bearer(sessionToken),
  });
  return {
    conversationId: data.conversation_id,
    body: data.body,
    messageCount: data.message_count,
    createdAt: data.created_at,
  };
}

export async function getManualReviewComplaints(
  sessionToken: string,
): Promise<{ complaints: ComplaintListItem[]; canSeeFraudCases: boolean }> {
  const response = await request<{
    complaints: ApiComplaintRow[];
    can_see_fraud_cases: boolean;
  }>("/api/v1/staff/complaints/manual-review", { headers: bearer(sessionToken) });

  return {
    complaints: (response.complaints ?? []).map(toComplaintRow),
    canSeeFraudCases: response.can_see_fraud_cases,
  };
}

/** Nhân viên xử lý một ca xem xét thủ công — lối ra duy nhất cho ticket không có đề xuất. */
export function reviewManualComplaint(
  ticketId: string,
  sessionToken: string,
  payload: {
    action: ManualReviewAction;
    note: string;
    category?: ComplaintCategory;
    reasonCode?: string;
    clauseCode?: string;
  },
) {
  return request<{ ticket_id: string; state: string; message: string }>(
    `/api/v1/staff/complaints/${ticketId}/review`,
    {
      method: "POST",
      headers: bearer(sessionToken),
      body: JSON.stringify({
        action: payload.action,
        note: payload.note,
        category: payload.category,
        reason_code: payload.reasonCode,
        clause_code: payload.clauseCode,
      }),
    },
  );
}

// ------------------------------------------------- S10 · chạy thử nội bộ

/**
 * Chạy engine điều tra trực tiếp trên một giao dịch, không tạo ticket.
 *
 * Endpoint chỉ tồn tại khi backend bật `ENABLE_DEBUG_INVESTIGATE`; nếu tắt,
 * backend trả 404 và giao diện báo đúng nguyên nhân thay vì "không tìm thấy".
 */
export async function fetchWorkflowVersions(): Promise<WorkflowVersionSummary[]> {
  const versions = await request<
    Array<{ version_id: string; semver: string; status: string; rule_count: number }>
  >("/api/v1/internal/debug/workflow-versions");

  return versions.map((version) => ({
    versionId: version.version_id,
    semver: version.semver,
    status: version.status,
    ruleCount: version.rule_count,
  }));
}

export async function runDryRunInvestigation(input: {
  txId: string;
  category: ComplaintCategory;
  authenticatedUserId: string;
  workflowVersionId?: string | null;
}): Promise<DryRunResult> {
  const result = await request<{
    classification: string | null;
    evidence: string[];
    clause_code: string | null;
    state: string;
    tool_calls: Array<{ timestamp: string; tool_name: string; output_summary: string }>;
    details: {
      matched_tx_id: string | null;
      duplicate_amount: number | null;
      time_gap_seconds: number | null;
      source: string | null;
    } | null;
    workflow_version_id: string | null;
    workflow_semver: string | null;
    rule_id: string | null;
  }>("/api/v1/internal/debug/investigate", {
    method: "POST",
    body: JSON.stringify({
      tx_id: input.txId,
      category: input.category,
      authenticated_user_id: input.authenticatedUserId,
      workflow_version_id: input.workflowVersionId ?? null,
    }),
  });

  return {
    classification: result.classification,
    evidence: result.evidence ?? [],
    clauseCode: result.clause_code,
    state: result.state,
    toolCalls: (result.tool_calls ?? []).map((call) => ({
      timestamp: call.timestamp,
      toolName: call.tool_name,
      outputSummary: call.output_summary,
    })),
    details: result.details
      ? {
          matchedTxId: result.details.matched_tx_id,
          duplicateAmount: result.details.duplicate_amount,
          timeGapSeconds: result.details.time_gap_seconds,
          source: result.details.source,
        }
      : null,
    workflowVersionId: result.workflow_version_id,
    workflowSemver: result.workflow_semver,
    ruleId: result.rule_id,
  };
}

export function getPolicy(clauseCode: string, at?: string) {
  const query = at ? `?at=${encodeURIComponent(at)}` : "";
  return request<{
    policy_id: string;
    clause_code: string;
    source_type: string;
    source_ref: string;
    outcome: string;
    citation_customer: string;
    citation_internal: string;
  }>(`/api/v1/policies/${clauseCode}${query}`);
}

// ---------------------------------------------------------------- workflow v2

export async function getWorkflowVersions(token?: string): Promise<WorkflowVersion[]> {
  const headers = token ? bearer(token) : undefined;
  const res = await request<WorkflowVersion[] | { versions: WorkflowVersion[] }>("/api/v1/workflow/versions", { headers }).catch(() => []);
  if (Array.isArray(res)) return res;
  if (res && Array.isArray(res.versions)) return res.versions;
  return [];
}

interface RawWorkflowVersionResponse {
  version_id: string;
  workflow_id: string;
  version: string;
  status: string;
  authored_by: string;
  param_version_id?: string;
  content_hash?: string;
  source_yaml?: string;
  created_at: string;
  activated_at?: string;
  change_request?: {
    request_id: string;
    status: string;
    summary: string;
    submitted_by: string;
    submitted_at?: string;
  };
  signatures?: Array<{
    signature_id: string;
    approver_id: string;
    role: string;
    note?: string;
    signed_at: string;
  }>;
  dry_run_report?: Record<string, unknown>;
}

export async function getWorkflowVersionDetail(versionId: string, token?: string): Promise<WorkflowVersion> {
  const headers = token ? bearer(token) : undefined;
  const res = await request<RawWorkflowVersionResponse>(`/api/v1/workflow/versions/${versionId}`, { headers });
  return {
    versionId: res.version_id,
    workflowId: res.workflow_id,
    version: Number(res.version) || 1,
    status: res.status as WorkflowVersion["status"],
    authoredBy: res.authored_by,
    paramVersionId: res.param_version_id,
    contentHash: res.content_hash,
    sourceYaml: res.source_yaml,
    createdAt: res.created_at,
    activatedAt: res.activated_at,
    changeRequest: res.change_request
      ? {
          requestId: res.change_request.request_id,
          versionId: res.version_id,
          status: res.change_request.status as WorkflowChangeRequest["status"],
          summary: res.change_request.summary,
          submittedBy: res.change_request.submitted_by,
          submittedAt: res.change_request.submitted_at || res.created_at,
        }
      : null,
    signatures: (res.signatures || []).map((s) => ({
      signatureId: s.signature_id,
      approverId: s.approver_id,
      role: s.role,
      note: s.note ?? null,
      signedAt: s.signed_at,
    })),
    dryRunReport: (res.dry_run_report as unknown as WorkflowDryRunReport) || null,
  };
}

export async function submitWorkflowVersion(
  versionId: string,
  payload: { summary: string; natural_language_input?: string; dryrun_report?: Record<string, unknown>; dryrun_blocking_flags?: string[] },
  token: string,
) {
  return request<{ version_id: string; status: string; request_id: string }>(
    `/api/v1/workflow/versions/${versionId}/submit`,
    {
      method: "POST",
      headers: bearer(token),
      body: JSON.stringify({
        summary: payload.summary,
        natural_language_input: payload.natural_language_input,
        dryrun_report: payload.dryrun_report,
        dryrun_blocking_flags: payload.dryrun_blocking_flags,
      }),
    },
  );
}

export async function approveWorkflowVersion(
  versionId: string,
  payload: { note?: string; decision?: string; has_orange_flags?: boolean },
  token: string,
) {
  return request<{ version_id: string; status: string; message?: string }>(`/api/v1/workflow/versions/${versionId}/approve`, {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({
      note: payload.note,
      decision: payload.decision || "APPROVE",
      has_orange_flags: payload.has_orange_flags || false,
    }),
  });
}

export async function activateWorkflowVersion(versionId: string, token: string) {
  return request<{ version_id: string; status: string; activated_at?: string }>(`/api/v1/workflow/versions/${versionId}/activate`, {
    method: "POST",
    headers: bearer(token),
  });
}

export async function rollbackWorkflowVersion(
  versionId: string,
  payload: { note: string },
  token: string,
) {
  return request<{ version_id: string; status: string; rolled_back_at?: string }>(`/api/v1/workflow/versions/${versionId}/rollback`, {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({ note: payload.note }),
  });
}

interface RawWorkflowParamResponse {
  param_version_id: string;
  version: string | number;
  status: string;
  params: unknown;
  activated_at?: string;
}

export async function getWorkflowParams(token?: string): Promise<WorkflowParamVersion> {
  const headers = token ? bearer(token) : undefined;
  const res = await request<RawWorkflowParamResponse>("/api/v1/workflow/params", { headers });
  return {
    paramVersionId: res.param_version_id,
    version: Number(res.version) || 1,
    status: res.status as WorkflowParamVersion["status"],
    params: res.params as WorkflowParamVersion["params"],
    activatedAt: res.activated_at,
  };
}

export async function createWorkflowParamVersion(
  payload: { params: Record<string, unknown> },
  token: string,
): Promise<WorkflowParamVersion> {
  const res = await request<RawWorkflowParamResponse>("/api/v1/workflow/params", {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({ params: payload.params }),
  });
  return {
    paramVersionId: res.param_version_id,
    version: Number(res.version) || 1,
    status: res.status as WorkflowParamVersion["status"],
    params: (payload.params as unknown) as WorkflowParamVersion["params"],
    activatedAt: res.activated_at,
  };
}



// ----------------------------------------- W1–W4 · registry bảng quyết định

/** Một dòng rule như màn W2 hiển thị. Giữ nguyên hình dạng của registry. */
export interface DecisionRule {
  rule_id: string;
  category: string;
  priority: number;
  when: Record<string, unknown>;
  then: Record<string, unknown>;
}

export interface RulePayload {
  version_id: string;
  semver: string;
  status: string;
  rules: { decision_rules: DecisionRule[] };
  [key: string]: unknown;
}

export interface ValidationFinding {
  validator_rule: number;
  rule_id: string | null;
  category: string | null;
  message: string;
}

export interface WorkflowDraft {
  semver: string;
  payload: RulePayload;
  author_id: string;
  parent_semver: string;
  status: string;
  signatures: Array<{ approver_id: string; role: string; note: string; signed_at: string }>;
  simulation: SimulationReport | null;
}

export interface SimulationReport {
  baseline_semver: string;
  candidate_semver: string;
  total_cases: number;
  unchanged: number;
  changed: number;
  has_blocking_flags: boolean;
  modified_rule_ids: string[];
  changes: Array<{
    case_id: string;
    category: string;
    severity: "red" | "orange" | "grey";
    label: string;
    before_rule_id: string;
    after_rule_id: string;
    before_state: string;
    after_state: string;
    amount_delta: number;
  }>;
  coverage: Array<{
    rule_id: string;
    hit_count: number;
    total_cases: number;
    modified: boolean;
    uncovered: boolean;
  }>;
  errors: string[];
}

export interface RegistryOverview {
  versions: Array<{ version_id: string; semver: string; status: string; rule_count: number }>;
  drafts: WorkflowDraft[];
}

export function getRegistryOverview(token: string) {
  return request<RegistryOverview>("/api/v1/workflows", { headers: bearer(token) });
}

export function getRegistryRules(semver: string, token: string) {
  return request<RulePayload>(`/api/v1/workflows/${encodeURIComponent(semver)}/rules`, {
    headers: bearer(token),
  });
}

export function createRegistryDraft(semver: string, token: string) {
  return request<WorkflowDraft>("/api/v1/workflows/drafts", {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({ semver }),
  });
}

export function saveRegistryRules(semver: string, payload: RulePayload, token: string) {
  return request<WorkflowDraft>(`/api/v1/workflows/${encodeURIComponent(semver)}/rules`, {
    method: "PUT",
    headers: bearer(token),
    body: JSON.stringify({ payload }),
  });
}

export function simulateRegistryDraft(semver: string, token: string) {
  return request<SimulationReport>(`/api/v1/workflows/${encodeURIComponent(semver)}/simulate`, {
    method: "POST",
    headers: bearer(token),
  });
}

export function signRegistryDraft(semver: string, note: string, token: string) {
  return request<WorkflowDraft>(`/api/v1/workflows/${encodeURIComponent(semver)}/sign`, {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({ note }),
  });
}

export function activateRegistryDraft(semver: string, token: string) {
  return request<{ semver: string; previous_semver: string }>(
    `/api/v1/workflows/${encodeURIComponent(semver)}/activate`,
    { method: "POST", headers: bearer(token) },
  );
}

export function rollbackRegistryVersion(semver: string, note: string, token: string) {
  return request<{ semver: string; previous_semver: string }>(
    `/api/v1/workflows/${encodeURIComponent(semver)}/rollback`,
    { method: "POST", headers: bearer(token), body: JSON.stringify({ note }) },
  );
}

/** Schema form tiếp nhận, đọc từ bản workflow đang chạy. */
export interface IntakeSchema {
  workflow_version_id?: string;
  semver?: string;
  categories: Array<{
    value: string;
    label: string;
    reason_codes: Array<{ value: string; label: string }>;
    required_fields: string[];
  }>;
  merchant_types: Array<{ value: string; label: string }>;
}

export function getIntakeSchema() {
  return request<IntakeSchema>("/api/v1/workflows/intake-schema");
}

// -------------------------------------------------------- conversations (R1)

export interface ConversationMessage {
  message_id: string;
  role: "customer" | "system" | "agent";
  body: string;
  created_at: string;
  ticket_state?: string | null;
}

export interface ConversationView {
  conversation_id: string;
  customer_id: string;
  conversation_type?: "complaint_intake" | "policy_qa";
  ticket_id?: string | null;
  phase: "OPEN" | "LOCKED" | "ENDED";
  can_send_message: boolean;
  locked_reason?: string | null;
  sla_deadline?: string | null;
  created_at: string;
  messages: ConversationMessage[];
}

export function createConversation(token: string, conversationType: "complaint_intake" | "policy_qa" = "complaint_intake") {
  return request<ConversationView>("/api/v1/conversations", {
    method: "POST",
    headers: bearer(token),
    body: JSON.stringify({ conversation_type: conversationType }),
  });
}

export function getLatestConversation(token: string, conversationType: "complaint_intake" | "policy_qa") {
  return request<ConversationView>(`/api/v1/conversations/latest?type=${conversationType}`, { headers: bearer(token) });
}

export interface IntakeAction { kind: string; label: string; tx_id?: string | null; field?: string | null; value?: string | null; confirmation_token?: string | null; }
export interface IntakeTurn {
  conversation_id: string; intake_state: string; phase: "OPEN" | "LOCKED" | "ENDED"; can_send_message: boolean;
  question?: string | null; candidates: Array<{ tx_id: string; amount: number; created_at: string; status: string; counterparty?: string | null; reference_code?: string | null }>;
  next_actions: IntakeAction[]; confirmation?: { confirmation_token: string; category_label: string; reason_label: string; tx_id: string; amount: number; created_at: string; note: string } | null;
  ticket_id?: string | null; messages: ConversationMessage[];
}
export function runIntakeTurn(conversationId: string, token: string, payload: { text?: string; action?: Omit<IntakeAction, "label" | "confirmation_token"> }) {
  return request<IntakeTurn>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/intake/turn`, { method: "POST", headers: bearer(token), body: JSON.stringify(payload) });
}
export function confirmIntake(conversationId: string, token: string, confirmationToken: string) {
  return request<IntakeTurn>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/intake/confirm`, { method: "POST", headers: bearer(token), body: JSON.stringify({ confirmation_token: confirmationToken }) });
}
export interface PolicyTurn { conversation_id: string; phase: "OPEN" | "LOCKED" | "ENDED"; can_send_message: boolean; answer: string; citations: Array<{ clause_code: string; citation_customer?: string | null; source_doc?: string | null; page?: number | null; excerpt?: string | null }>; messages: ConversationMessage[]; }
export function runPolicyTurn(conversationId: string, token: string, text: string) {
  return request<PolicyTurn>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/policy/turn`, { method: "POST", headers: bearer(token), body: JSON.stringify({ text }) });
}

export function sendConversationMessage(
  conversationId: string,
  body: string,
  token: string,
) {
  return request<ConversationMessage>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "POST",
      headers: bearer(token),
      body: JSON.stringify({ body }),
    },
  );
}

export function getConversation(conversationId: string, token: string) {
  return request<ConversationView>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    { headers: bearer(token) },
  );
}

export function attachTicketToConversation(
  conversationId: string,
  ticketId: string,
  token: string,
) {
  return request<ConversationView>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/attach`,
    {
      method: "POST",
      headers: bearer(token),
      body: JSON.stringify({ ticket_id: ticketId }),
    },
  );
}

// -------------------------------------------------------- NLU classify (R1)

export interface NLUClassification {
  category: string;
  reason_code: string;
  confidence: number;
  evidence_span: [number, number];
  behavioral_description: string;
}

export function classifyComplaintNote(
  note: string,
  transactionContext?: Record<string, unknown>,
) {
  return request<NLUClassification>("/api/v1/nlu/classify", {
    method: "POST",
    body: JSON.stringify({
      note,
      transaction_context: transactionContext ?? null,
    }),
  });
}

export interface AssistantTriage {
  category: ComplaintCategory;
  reason_code: string;
  confidence: number;
  evidence: string;
  mode: "llm" | "simulation";
  confirmation_message: string;
}

export function triageAssistantComplaint(note: string, sessionToken: string) {
  return request<AssistantTriage>("/api/v1/assistant/complaint-triage", {
    method: "POST",
    headers: bearer(sessionToken),
    body: JSON.stringify({ note }),
  });
}

export function askAssistantPolicy(query: string, sessionToken: string, context: string[] = []) {
  return request<PolicySearchResult>("/api/v1/assistant/policy-question", {
    method: "POST",
    headers: bearer(sessionToken),
    body: JSON.stringify({ query, context }),
  });
}

// -------------------------------------------------------- policy citation

export interface PolicyCitation {
  clause_code: string;
  source_type: string;
  source_doc: string;
  page: number | null;
  anchor_text: string;
  excerpt: string;
  citation_customer: string;
}

export function getPolicyCitation(clauseCode: string) {
  return request<PolicyCitation>(
    `/api/v1/policies/${encodeURIComponent(clauseCode)}/citation`,
  );
}

export interface PolicySearchResult {
  answer: string;
  citations: Array<{
    clause_code: string;
    source_ref?: string;
    citation_customer?: string;
  }>;
}

export function searchPolicies(query: string, staffToken: string) {
  return request<PolicySearchResult>("/api/v1/policies/search", {
    method: "POST",
    headers: bearer(staffToken),
    body: JSON.stringify({ query }),
  });
}


export interface WalletReturn {
  ticket_id: string;
  tx_id: string;
  amount: number;
  transferred_at: string;
  state: string;
  deadline: string | null;
  reminded: boolean;
}

export function getReturns(token: string) {
  return request<WalletReturn[]>("/api/v1/wallet/returns", { headers: bearer(token) });
}

export function decideReturn(token: string, ticket: string, action: "accept" | "reject", otp?: string) {
  return request<{ state: string }>(`/api/v1/wallet/returns/${encodeURIComponent(ticket)}`, {
    method: "POST", headers: bearer(token), body: JSON.stringify({ action, otp }),
  });
}

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  approveProposal,
  checkBackend,
  getApprovalQueue,
  getCaseDetail,
  getRecentTransactions,
  getTicket,
  runDryRunInvestigation,
  staffLogin,
  verifyOtp,
} from "../lib/api";
import type { StaffSession } from "../types";

function mockFetch(body: unknown, init: { status?: number; ok?: boolean } = {}) {
  const status = init.status ?? 200;
  const fetchMock = vi.fn().mockResolvedValue({
    ok: init.ok ?? status < 400,
    status,
    statusText: "",
    text: async () => JSON.stringify(body),
    json: async () => body,
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const staff: StaffSession = {
  approverId: "nv_103",
  fullName: "Le Van L3",
  role: "staff_l3",
  tier: "L3",
  roleLevel: 3,
  sessionToken: "staff-token",
  expiresAt: "2099-01-01T00:00:00Z",
};

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("xử lý lỗi", () => {
  it("dịch mã lỗi backend sang câu tiếng Việt cho người dùng", async () => {
    mockFetch({ detail: { error_code: "DUPLICATE_TICKET", message: "DUPLICATE_TICKET" } }, { status: 409 });

    await expect(getTicket("TCK-1", "token")).rejects.toThrowError(
      "Bạn đã có một khiếu nại đang xử lý cho giao dịch này.",
    );
  });

  it("giữ mã lỗi để nơi gọi phân nhánh được", async () => {
    mockFetch({ detail: { error_code: "NOT_OWNER" } }, { status: 403 });

    await expect(getTicket("TCK-1", "token")).rejects.toMatchObject({
      status: 403,
      errorCode: "NOT_OWNER",
    });
  });

  it("dùng thông điệp của backend khi mã lỗi chưa có bản dịch", async () => {
    mockFetch({ detail: { error_code: "MA_LOI_LA", message: "Chi tiết từ backend" } }, { status: 400 });

    await expect(getTicket("TCK-1", "token")).rejects.toThrowError("Chi tiết từ backend");
  });

  it("báo mất kết nối thay vì để lộ lỗi mạng thô", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    await expect(getTicket("TCK-1", "token")).rejects.toThrowError(
      "Không kết nối được tới máy chủ. Vui lòng thử lại.",
    );
  });

  it("checkBackend trả false thay vì ném lỗi khi API chết", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));

    await expect(checkBackend()).resolves.toBe(false);
  });
});

describe("phiên khách hàng", () => {
  it("suy ra account_id từ customer_id trả về", async () => {
    mockFetch({
      authenticated_user_id: "cus_882",
      session_token: "tok",
      expires_at: "2026-08-14T10:15:00Z",
    });

    const session = await verifyOtp("0901234567", "482910");
    expect(session.accountId).toBe("acc_882");
    expect(session.phoneNumber).toBe("0901234567");
  });
});

describe("chuyển đổi dữ liệu", () => {
  it("ánh xạ trạng thái giao dịch sang nhãn tiếng Việt", async () => {
    mockFetch({
      transactions: [
        { tx_id: "GD-1", amount: 1000, created_at: "2026-08-05T09:00:00Z", status: "SUCCESS" },
        { tx_id: "GD-2", amount: 2000, created_at: "2026-08-05T09:00:00Z", status: "PROCESSING" },
        { tx_id: "GD-3", amount: 3000, created_at: "2026-08-05T09:00:00Z", status: "FAILED" },
        { tx_id: "GD-4", amount: 4000, created_at: "2026-08-05T09:00:00Z", status: "TRANG_THAI_LA" },
      ],
    });

    const items = await getRecentTransactions("acc_882", "token");
    expect(items.map((item) => item.status)).toEqual([
      "Thành công",
      "Đang xử lý",
      "Thất bại",
      "Đang xử lý",
    ]);
    expect(items[0].createdAtIso).toBe("2026-08-05T09:00:00Z");
  });

  it("điền mặc định an toàn cho ticket thiếu trường tùy chọn", async () => {
    mockFetch({
      ticket_id: "TCK-1",
      customer_id: "cus_882",
      category: "tru_tien_hai_lan",
      classification: null,
      state: "INVESTIGATING",
      evidence: [],
      timeline: [],
      proposal_id: null,
      response_message: null,
      created_at: "2026-08-14T00:00:00Z",
      updated_at: "2026-08-14T00:00:00Z",
    });

    const ticket = await getTicket("TCK-1", "token");
    expect(ticket.appealCount).toBe(0);
    expect(ticket.evidence).toEqual([]);
    expect(ticket.timeline).toEqual([]);
  });

  it("giữ nguyên ngữ cảnh ticket trong hàng chờ phê duyệt", async () => {
    mockFetch({
      proposals: [
        {
          proposal_id: "RP-1",
          ticket_id: "TCK-1",
          amount: 3200000,
          risk_score: "low",
          recommended_tier: "L3",
          status: "AWAITING_APPROVAL",
          can_approve: true,
          sla_deadline: "2026-08-15T00:00:00Z",
          created_at: "2026-08-14T00:00:00Z",
          customer_id: "cus_882",
          category: "tru_tien_hai_lan",
          classification: "trung_lap_ky_thuat",
          ticket_state: "PENDING_APPROVAL",
          option: "hoan_tien_giao_dich_trung",
          fraud_flag: "none",
        },
      ],
    });

    const [item] = await getApprovalQueue("L3", "token");
    expect(item.customerId).toBe("cus_882");
    expect(item.classification).toBe("trung_lap_ky_thuat");
    expect(item.canApprove).toBe(true);
  });

  it("dựng hồ sơ quyết định đầy đủ từ payload backend", async () => {
    mockFetch({
      proposal: {
        proposal_id: "RP-1",
        ticket_id: "TCK-1",
        amount: 3200000,
        option: "hoan_tien_giao_dich_trung",
        risk_score: "low",
        fraud_flag: "none",
        clause_code: "SOP-DUP-INTERNAL",
        recommended_tier: "L3",
        sla_deadline: "2026-08-15T00:00:00Z",
        status: "AWAITING_APPROVAL",
        evidence: ["matched_tx_GD-3004"],
        created_at: "2026-08-14T00:00:00Z",
        superseded_proposal_id: null,
      },
      ticket: {
        ticket_id: "TCK-1",
        customer_id: "cus_882",
        category: "tru_tien_hai_lan",
        reason_code: "trung_2_lan_cung_don",
        classification: "trung_lap_ky_thuat",
        state: "PENDING_APPROVAL",
        note: "Bị trừ hai lần",
        evidence: [],
        created_at: "2026-08-14T00:00:00Z",
      },
      policy: {
        clause_code: "SOP-DUP-INTERNAL",
        citation_internal: "Nội dung nội bộ",
        citation_customer: "Nội dung cho khách",
      },
      routing_history: [{ id: 1, kind: "initial", tier: "L3", reasons: ["Cờ nghi ngờ gian lận yêu cầu L3."] }],
      risk_factors: [{ level: "low", label: "Không phát hiện", detail: "Đạt" }],
      approval_chain: [
        {
          approval_id: "AP-1",
          proposal_id: "RP-1",
          tier: "L3",
          approver_id: "nv_103",
          decision: "APPROVED",
          note: "ok",
          amount_before: null,
          amount_after: null,
          decided_at: "2026-08-14T01:00:00Z",
        },
      ],
      timeline: [
        {
          log_id: "LOG-1",
          ticket_id: "TCK-1",
          actor: "AI_AGENT",
          action: "CREATE_TICKET",
          input_hash: "a".repeat(64),
          output_summary: "Đã tạo",
          approval_id: null,
          timestamp: "2026-08-14T00:00:00Z",
        },
      ],
    });

    const detail = await getCaseDetail("RP-1", "token");
    expect(detail.proposal.recommendedTier).toBe("L3");
    expect(detail.routingHistory?.[0].reasons).toEqual(["Cờ nghi ngờ gian lận yêu cầu L3."]);
    expect(detail.policy.citationInternal).toBe("Nội dung nội bộ");
    expect(detail.riskFactors).toHaveLength(1);
    expect(detail.approvalChain[0].approverId).toBe("nv_103");
    expect(detail.timeline[0].logId).toBe("LOG-1");
  });

  it("chuyển kết quả chạy thử S10 sang dạng camelCase", async () => {
    mockFetch({
      classification: "trung_lap_ky_thuat",
      evidence: ["matched_tx_GD-3004"],
      clause_code: "SOP-DUP-INTERNAL",
      state: "PENDING_APPROVAL",
      tool_calls: [
        { timestamp: "2026-08-14T00:00:00Z", tool_name: "check_duplicate_transaction", output_summary: "ok" },
      ],
      details: {
        matched_tx_id: "GD-3004",
        duplicate_amount: 3200000,
        time_gap_seconds: 8,
        source: "internal",
      },
    });

    const result = await runDryRunInvestigation({
      txId: "GD-3003",
      category: "tru_tien_hai_lan",
      authenticatedUserId: "cus_882",
    });

    expect(result.toolCalls[0].toolName).toBe("check_duplicate_transaction");
    expect(result.details?.matchedTxId).toBe("GD-3004");
    expect(result.details?.timeGapSeconds).toBe(8);
  });
});

describe("xác thực nhân viên", () => {
  it("gắn token đã ký vào header cho thao tác phê duyệt", async () => {
    const fetchMock = mockFetch({ proposal_id: "RP-1", status: "APPROVED" });

    await approveProposal("RP-1", staff, "đã đối chiếu");

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers.Authorization).toBe("Bearer staff-token");
    expect(JSON.parse(init.body)).toEqual({ approver_id: "nv_103", note: "đã đối chiếu" });
  });

  it("trả hồ sơ và cấp thẩm quyền sau khi đăng nhập", async () => {
    mockFetch({
      profile: {
        approver_id: "nv_104",
        full_name: "Pham Van L4",
        role: "staff_l4",
        tier: "L4",
        role_level: 4,
      },
      session_token: "tok",
      expires_at: "2026-08-14T18:00:00Z",
    });

    const session = await staffLogin("nv_104", "resolvepay-demo");
    expect(session.tier).toBe("L4");
    expect(session.roleLevel).toBe(4);
  });

  it("báo đúng nguyên nhân khi sai mật khẩu", async () => {
    mockFetch({ detail: { error_code: "INVALID_STAFF_CREDENTIALS" } }, { status: 401 });

    await expect(staffLogin("nv_103", "sai")).rejects.toThrowError(
      "Mã nhân viên hoặc mật khẩu không đúng.",
    );
  });
});

describe("ApiError", () => {
  it("mang theo status để nơi gọi phân nhánh 404 với lỗi khác", () => {
    const error = new ApiError(404, "không thấy", "NOT_FOUND");
    expect(error.status).toBe(404);
    expect(error.errorCode).toBe("NOT_FOUND");
    expect(error).toBeInstanceOf(Error);
  });
});

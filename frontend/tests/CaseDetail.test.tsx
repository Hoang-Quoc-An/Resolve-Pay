import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CaseDetail } from "../app/features/approvals/CaseDetail";
import type { CaseDetail as CaseDetailData, StaffSession, StaffTier } from "../types";

function session(tier: StaffTier, roleLevel: number): StaffSession {
  return {
    approverId: `nv_10${roleLevel}`,
    fullName: `Nhân viên ${tier}`,
    role: `staff_l${roleLevel}`,
    tier,
    roleLevel,
    sessionToken: "tok",
    expiresAt: "2099-01-01T00:00:00Z",
  };
}

function caseDetail(overrides: Partial<CaseDetailData["proposal"]> = {}): CaseDetailData {
  return {
    proposal: {
      proposalId: "RP-1",
      ticketId: "TCK-1",
      amount: 3200000,
      option: "hoan_tien_giao_dich_trung",
      riskScore: "low",
      fraudFlag: "none",
      clauseCode: "SOP-DUP-INTERNAL",
      recommendedTier: "L3",
      slaDeadline: "2099-01-01T00:00:00Z",
      status: "AWAITING_APPROVAL",
      evidence: ["matched_tx_GD-3004"],
      createdAt: "2026-08-14T00:00:00Z",
      supersededProposalId: null,
      ...overrides,
    },
    ticket: {
      ticketId: "TCK-1",
      customerId: "cus_882",
      category: "tru_tien_hai_lan",
      reasonCode: "trung_2_lan_cung_don",
      classification: "trung_lap_ky_thuat",
      state: "PENDING_APPROVAL",
      note: null,
      evidence: [],
      createdAt: "2026-08-14T00:00:00Z",
    },
    policy: {
      clauseCode: "SOP-DUP-INTERNAL",
      citationInternal: "Trùng lặp kỹ thuật phía ví.",
      citationCustomer: "Giao dịch thừa sẽ được hoàn lại.",
    },
    riskFactors: [
      { level: "low", label: "Không phát hiện phản chứng tự động", detail: "Các kiểm tra đều đạt." },
    ],
    approvalChain: [],
    timeline: [],
  };
}

const noop = () => {};
const RUNNER_INTERACTION_TIMEOUT_MS = 15_000;

describe("thẩm quyền phê duyệt", () => {
  it("cho phép thao tác khi cấp nhân viên đủ thẩm quyền", () => {
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "Phê duyệt" })).toBeEnabled();
    expect(screen.queryByText(/vượt thẩm quyền/i)).not.toBeInTheDocument();
  });

  it("chặn thao tác và nói rõ lý do khi hồ sơ vượt cấp", () => {
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L1", 1)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByText(/vượt thẩm quyền phê duyệt của bạn/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Phê duyệt" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Từ chối" })).toBeDisabled();
  });

  it("cấp cao hơn vẫn duyệt được hồ sơ cấp thấp", () => {
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L4", 4)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "Phê duyệt" })).toBeEnabled();
  });

  it("khóa hồ sơ đã có quyết định", () => {
    render(
      <CaseDetail
        detail={caseDetail({ status: "EXECUTED" })}
        session={session("L4", 4)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByText(/hồ sơ đã có quyết định/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Phê duyệt" })).toBeDisabled();
  });
});

describe("ghi chú bắt buộc", () => {
  it("không mở hộp xác nhận khi chưa nhập ghi chú", async () => {
    const onDecision = vi.fn();
    const user = userEvent.setup();
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={onDecision}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Phê duyệt" }));

    expect(screen.getByText(/ghi chú là bắt buộc/i)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(onDecision).not.toHaveBeenCalled();
  });

  it("gửi quyết định kèm ghi chú sau khi người duyệt xác nhận", async () => {
    const onDecision = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={onDecision}
      />,
    );

    await user.type(screen.getByLabelText(/ghi chú người duyệt/i), "Đã đối chiếu hai giao dịch trùng.");
    await user.click(screen.getByRole("button", { name: "Phê duyệt" }));

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/xác nhận phê duyệt/i)).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Phê duyệt" }));

    expect(onDecision).toHaveBeenCalledWith("approve", {
      note: "Đã đối chiếu hai giao dịch trùng.",
      newAmount: undefined,
    });
  }, RUNNER_INTERACTION_TIMEOUT_MS);

  it("người duyệt hủy được ở bước xác nhận", async () => {
    const onDecision = vi.fn();
    const user = userEvent.setup();
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={onDecision}
      />,
    );

    await user.type(screen.getByLabelText(/ghi chú người duyệt/i), "ghi chú");
    await user.click(screen.getByRole("button", { name: "Từ chối" }));
    await user.click(screen.getByRole("button", { name: "Quay lại" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(onDecision).not.toHaveBeenCalled();
  }, RUNNER_INTERACTION_TIMEOUT_MS);
});

describe("hồ sơ quyết định", () => {
  it("hiển thị bằng chứng và căn cứ chính sách thật, không phải chỗ giữ chỗ", () => {
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByText("matched_tx_GD-3004")).toBeInTheDocument();
    expect(screen.getByText("SOP-DUP-INTERNAL")).toBeInTheDocument();
    expect(screen.getByText("Trùng lặp kỹ thuật phía ví.")).toBeInTheDocument();
  });

  it("luôn hiện mục phản chứng ngay trên hàng nút quyết định", () => {
    render(
      <CaseDetail
        detail={caseDetail()}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByText(/phản chứng và rủi ro cần cân nhắc/i)).toBeInTheDocument();
    expect(screen.getByText("Không phát hiện phản chứng tự động")).toBeInTheDocument();
  });

  it("nói rõ khi hồ sơ chưa có bằng chứng thay vì bịa dữ liệu", () => {
    const detail = caseDetail();
    detail.proposal.evidence = [];
    render(
      <CaseDetail detail={detail} session={session("L3", 3)} onBack={noop} onDecision={vi.fn()} />,
    );

    expect(screen.getByText(/không ghi nhận bằng chứng đối chiếu nào/i)).toBeInTheDocument();
  });

  it("chỉ ra hồ sơ khiếu nại lại thay thế đề xuất nào", () => {
    render(
      <CaseDetail
        detail={caseDetail({ supersededProposalId: "RP-CU" })}
        session={session("L3", 3)}
        onBack={noop}
        onDecision={vi.fn()}
      />,
    );

    expect(screen.getByText("RP-CU")).toBeInTheDocument();
  });
});

describe("căn cứ chọn cấp duyệt", () => {
  it("hiển thị tuần tự lý do xếp cấp và chuyển cấp", () => {
    const detail = caseDetail();
    detail.routingHistory = [
      { id: 1, kind: "initial", tier: "L2", reasons: ["350.000 đồng thuộc L2."] },
      { id: 2, kind: "sla", tier: "L3", reasons: ["Quá hạn xử lý ở L2, chuyển hồ sơ lên L3."] },
    ];
    render(<CaseDetail detail={detail} session={session("L1", 1)} onBack={noop} onDecision={vi.fn()} />);
    const panel = within(screen.getByRole("region", { name: "Căn cứ chọn cấp duyệt" }));
    expect(panel.getByRole("heading")).toHaveTextContent("Vì sao hồ sơ cần L3 duyệt?");
    const events = panel.getAllByRole("listitem");
    expect(events[0]).toHaveTextContent("350.000 đồng thuộc L2");
    expect(events[1]).toHaveTextContent("Quá hạn xử lý ở L2");
  });

  it("thông báo khi hồ sơ cũ thiếu lịch sử", () => {
    render(<CaseDetail detail={caseDetail()} session={session("L3", 3)} onBack={noop} onDecision={vi.fn()} />);
    expect(screen.getByText("Hồ sơ chưa có bản ghi giải thích cấp duyệt.")).toBeVisible();
  });
});

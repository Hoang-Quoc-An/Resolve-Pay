import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { WorkflowApprovalView } from "../app/nhan-vien/workflow/[versionId]/duyet/page";
import * as api from "../lib/api";
import type { StaffSession, WorkflowVersion } from "../types";

vi.mock("next/navigation", () => ({
  useParams: () => ({ versionId: "wv_test_01" }),
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
  }),
}));

function mockSession(role: string, approverId: string = "nv_104"): StaffSession {
  return {
    approverId,
    fullName: `Test Staff ${approverId}`,
    role,
    tier: "L4",
    roleLevel: 4,
    sessionToken: "mock-token",
    expiresAt: "2099-01-01T00:00:00Z",
  };
}

function mockVersion(overrides: Partial<WorkflowVersion> = {}): WorkflowVersion {
  return {
    versionId: "wv_test_01",
    workflowId: "tru_tien_hai_lan",
    version: 2,
    status: "AWAITING_SIGNATURES",
    authoredBy: "nv_editor_01",
    contentHash: "abcdef1234567890",
    sourceYaml: "category: tru_tien_hai_lan\nversion: 2",
    createdAt: "2026-08-18T10:00:00Z",
    activatedAt: null,
    changeRequest: {
      requestId: "cr_01",
      versionId: "wv_test_01",
      submittedBy: "nv_editor_01",
      submittedAt: "2026-08-18T10:30:00Z",
      summary: "Update duplicate window",
      status: "AWAITING_SIGNATURES",
    },
    signatures: [],
    dryRunReport: {
      totalTestCases: 13,
      changedDecisionsCount: 0,
      blockingFlags: [],
      warningFlags: [],
    },
    ...overrides,
  };
}

describe("WorkflowApprovalView Component (S14)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("chặn tác giả tự ký duyệt (Segregation of Duties)", async () => {
    const version = mockVersion({ authoredBy: "nv_author_01" });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);

    // Người dùng đăng nhập chính là tác giả
    const session = mockSession("workflow_editor", "nv_author_01");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      expect(screen.getByText(/tách bạch trách nhiệm/i)).toBeInTheDocument();
    });

    const approveBtn = screen.getByTestId("btn-approve");
    expect(approveBtn).toBeDisabled();
  });

  it("chặn role không đủ quyền ký (staff_l3 không được ký)", async () => {
    const version = mockVersion({ authoredBy: "nv_other" });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);

    const session = mockSession("staff_l3", "nv_l3_user");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      expect(screen.getByText(/không có quyền ký duyệt/i)).toBeInTheDocument();
    });

    const approveBtn = screen.getByTestId("btn-approve");
    expect(approveBtn).toBeDisabled();
  });

  it("disable nút Activate khi chưa đủ 2 chữ ký", async () => {
    const version = mockVersion({
      signatures: [
        {
          signatureId: "sig_1",
          approverId: "nv_editor_02",
          role: "workflow_editor",
          note: "Editor approved",
          signedAt: "2026-08-18T11:00:00Z",
        },
      ],
    });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);

    const session = mockSession("staff_l4", "nv_104");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      expect(screen.getByText(/Cần tối thiểu 2 chữ ký/i)).toBeInTheDocument();
    });

    const activateBtn = screen.getByTestId("btn-activate");
    expect(activateBtn).toBeDisabled();
  });

  it("disable hoàn toàn nút Submit và Activate khi có cờ đỏ", async () => {
    const version = mockVersion({
      signatures: [
        { signatureId: "s1", approverId: "nv_editor_02", role: "workflow_editor", note: "ok", signedAt: "2026-08-18T11:00:00Z" },
        { signatureId: "s2", approverId: "nv_105", role: "staff_l4", note: "ok", signedAt: "2026-08-18T11:05:00Z" },
      ],
      dryRunReport: {
        totalTestCases: 13,
        changedDecisionsCount: 1,
        blockingFlags: ["hitl_removed"],
        warningFlags: [],
      },
    });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);

    const session = mockSession("staff_l4", "nv_104");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      expect(screen.getByText(/CỜ ĐỎ CHẶN/i)).toBeInTheDocument();
    });

    const activateBtn = screen.getByTestId("btn-activate");
    expect(activateBtn).toBeDisabled();
    const approveBtn = screen.getByTestId("btn-approve");
    expect(approveBtn).toBeDisabled();
  });

  it("cho phép Staff L4 activate khi đủ 2 chữ ký và không có cờ đỏ", async () => {
    const version = mockVersion({
      signatures: [
        { signatureId: "s1", approverId: "nv_editor_02", role: "workflow_editor", note: "ok", signedAt: "2026-08-18T11:00:00Z" },
        { signatureId: "s2", approverId: "nv_105", role: "staff_l4", note: "L4 approved", signedAt: "2026-08-18T11:05:00Z" },
      ],
      dryRunReport: {
        totalTestCases: 13,
        changedDecisionsCount: 0,
        blockingFlags: [],
        warningFlags: [],
      },
    });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);
    const activateSpy = vi.spyOn(api, "activateWorkflowVersion").mockResolvedValue({ version_id: "wv_test_01", status: "ACTIVE" });

    const session = mockSession("staff_l4", "nv_104");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      const activateBtn = screen.getByTestId("btn-activate");
      expect(activateBtn).not.toBeDisabled();
    });

    await userEvent.click(screen.getByTestId("btn-activate"));
    expect(activateSpy).toHaveBeenCalledWith("wv_test_01", "mock-token");
  });

  it("yêu cầu note khi Staff L4 phê duyệt và hiển thị thông báo lỗi nếu thiếu note", async () => {
    const version = mockVersion({ authoredBy: "nv_author_other" });
    vi.spyOn(api, "getWorkflowVersionDetail").mockResolvedValue(version);

    const session = mockSession("staff_l4", "nv_104");

    render(<WorkflowApprovalView versionId="wv_test_01" session={session} />);

    await waitFor(() => {
      expect(screen.getByTestId("btn-approve")).not.toBeDisabled();
    });

    // Bấm approve khi chưa nhập note
    await userEvent.click(screen.getByTestId("btn-approve"));

    expect(screen.getByText(/Nhân viên cấp L4 bắt buộc phải nhập ghi chú/i)).toBeInTheDocument();
  });
});

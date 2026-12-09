import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { WorkflowParamsView } from "../app/nhan-vien/workflow/tham-so/page";
import * as api from "../lib/api";
import type { StaffSession, WorkflowParamVersion } from "../types";

function mockSession(role: string = "workflow_editor"): StaffSession {
  return {
    approverId: "nv_editor_01",
    fullName: "Workflow Editor",
    role,
    tier: "L3",
    roleLevel: 3,
    sessionToken: "mock-token",
    expiresAt: "2099-01-01T00:00:00Z",
  };
}

const mockActiveParam: WorkflowParamVersion = {
  paramVersionId: "pv_1_active",
  version: 1,
  status: "ACTIVE",
  params: {
    tier_limits: {
      L1: { max_amount: 200000 },
      L2: { max_amount: 500000 },
      L3: { max_amount: 5000000 },
      L4: { max_amount: null },
    },
    approval_sla_business_hours: {
      L1: 2,
      L2: 4,
      L3: 8,
      L4: 16,
    },
    duplicate_window_seconds: 600,
    velocity_threshold: 3,
    velocity_lookback_days: 30,
  },
  activatedAt: "2026-08-18T00:00:00Z",
};

describe("WorkflowParamsView Component (S15)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("hiển thị đúng tham số ACTIVE hiện hành", async () => {
    vi.spyOn(api, "getWorkflowParams").mockResolvedValue(mockActiveParam);

    render(<WorkflowParamsView session={mockSession()} />);

    await waitFor(() => {
      expect(screen.getByText("pv_1_active")).toBeInTheDocument();
      expect(screen.getByText(/200\.000/)).toBeInTheDocument();
      expect(screen.getByText(/500\.000/)).toBeInTheDocument();
    });
  });

  it("bắt lỗi client-side khi hạn mức không tăng đơn điệu hoặc chồng lấn (L2 <= L1)", async () => {
    vi.spyOn(api, "getWorkflowParams").mockResolvedValue(mockActiveParam);
    const createSpy = vi.spyOn(api, "createWorkflowParamVersion");

    render(<WorkflowParamsView session={mockSession()} />);

    await waitFor(() => {
      expect(screen.getByTestId("input-l1-max")).toBeInTheDocument();
    });

    const l1Input = screen.getByTestId("input-l1-max");
    const l2Input = screen.getByTestId("input-l2-max");

    // Đặt L1 = 500.000, L2 = 200.000 (vi phạm đơn điệu L1 < L2)
    await userEvent.clear(l1Input);
    await userEvent.type(l1Input, "500000");
    await userEvent.clear(l2Input);
    await userEvent.type(l2Input, "200000");

    await userEvent.click(screen.getByTestId("btn-submit-params"));

    expect(
      screen.getByText(/Hạn mức các cấp phải tăng đơn điệu nghiêm ngặt/i),
    ).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();
  });

  it("gọi API tạo draft mới khi form hợp lệ và hiển thị thông báo thành công", async () => {
    vi.spyOn(api, "getWorkflowParams").mockResolvedValue(mockActiveParam);
    const createSpy = vi.spyOn(api, "createWorkflowParamVersion").mockResolvedValue({
      paramVersionId: "pv_2_draft",
      version: 2,
      status: "DRAFT",
      params: mockActiveParam.params,
      createdBy: "nv_editor_01",
      createdAt: "2026-08-18T12:00:00Z",
    });

    render(<WorkflowParamsView session={mockSession()} />);

    await waitFor(() => {
      expect(screen.getByText("pv_1_active")).toBeInTheDocument();
    });

    await userEvent.click(screen.getByTestId("btn-submit-params"));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalled();
      expect(screen.getByText(/Đã tạo thành công phiên bản tham số mới/i)).toBeInTheDocument();
    });
  });

  it("ánh xạ đúng thông điệp lỗi tiếng Việt từ API khi gặp lỗi", async () => {
    vi.spyOn(api, "getWorkflowParams").mockResolvedValue(mockActiveParam);
    vi.spyOn(api, "createWorkflowParamVersion").mockRejectedValue(
      new api.ApiError(422, "Tham số không hợp lệ: các hạn mức L1-L4 phải tăng đơn điệu và không được có khoảng hở.", "INVALID_PARAM_PAYLOAD"),
    );

    render(<WorkflowParamsView session={mockSession()} />);

    await waitFor(() => {
      expect(screen.getByText("pv_1_active")).toBeInTheDocument();
    });

    await userEvent.click(screen.getByTestId("btn-submit-params"));

    await waitFor(() => {
      expect(
        screen.getByText(/Tham số không hợp lệ: các hạn mức L1-L4 phải tăng đơn điệu/i),
      ).toBeInTheDocument();
    });
  });
});

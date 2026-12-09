import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  getLatestConversation: vi.fn(), createConversation: vi.fn(), runPolicyTurn: vi.fn(),
  runIntakeTurn: vi.fn(), confirmIntake: vi.fn(),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), useSearchParams: () => ({ get: () => null }) }));
vi.mock("../lib/hooks", () => ({ useCustomerSession: () => ({ customerId: "CUS-1", sessionToken: "token" }), useHydrated: () => true }));
vi.mock("../app/components/CustomerShell", () => ({ CustomerShell: ({ children }: { children: ReactNode }) => <>{children}</> }));
vi.mock("../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../lib/api")>()), ...api }));

import type { ConversationMessage } from "../lib/api";
import AssistantHubPage from "../app/tro-ly/page";
import { AssistantTranscript } from "../app/features/assistant/AssistantTranscript";

const policyThread = (messages: ConversationMessage[] = [{ message_id: "m1", role: "customer", body: "Thời hạn bao lâu?", created_at: "2026-08-01" }], canSend = true) => ({
  conversation_id: "CNV-POLICY", customer_id: "CUS-1", conversation_type: "policy_qa" as const, phase: canSend ? "OPEN" as const : "LOCKED" as const, can_send_message: canSend, messages,
});

beforeEach(() => {
  vi.clearAllMocks();
  api.getLatestConversation.mockResolvedValue(policyThread());
  api.createConversation.mockResolvedValue(policyThread([]));
});

describe("Assistant hub conversation integration", () => {
  it("resume đúng policy thread đã lưu trên backend", async () => {
    render(<AssistantHubPage />);
    expect(await screen.findByText("Thời hạn bao lâu?")).toBeInTheDocument();
    expect(api.getLatestConversation).toHaveBeenCalledWith("token", "policy_qa");
  });

  it("giữ transcript khi hỏi policy nhiều lượt", async () => {
    api.runPolicyTurn.mockResolvedValue({ ...policyThread([
      { message_id: "m1", role: "customer", body: "Thời hạn bao lâu?", created_at: "2026-08-01" },
      { message_id: "m2", role: "agent", body: "Tối đa 30 ngày.", created_at: "2026-08-01" },
      { message_id: "m3", role: "customer", body: "Nếu quá hạn thì sao?", created_at: "2026-08-01" },
      { message_id: "m4", role: "agent", body: "Bạn có thể liên hệ hỗ trợ.", created_at: "2026-08-01" },
    ]), answer: "Bạn có thể liên hệ hỗ trợ.", citations: [] });
    const user = userEvent.setup(); render(<AssistantHubPage />);
    await screen.findByText("Thời hạn bao lâu?");
    await user.type(screen.getByLabelText("Nhập câu hỏi"), "Nếu quá hạn thì sao?");
    await user.click(screen.getByRole("button", { name: "Gửi" }));
    expect(await screen.findByText("Tối đa 30 ngày.")).toBeInTheDocument();
    expect(screen.getByText("Thời hạn bao lâu?")).toBeInTheDocument();
    expect(api.runPolicyTurn).toHaveBeenCalledWith("CNV-POLICY", "token", "Nếu quá hạn thì sao?");
  });

  it("chuyển candidate action nguyên vẹn về callback", async () => {
    const onAction = vi.fn();
    const ref = createRef<HTMLDivElement>();
    render(<AssistantTranscript mode="complaint" messages={[]} citations={[]} locked={false} ticketId={null} loading={false} transcriptRef={ref} onScroll={vi.fn()} onAction={onAction} intake={{ conversation_id: "CNV-1", intake_state: "SELECTING_TRANSACTION", phase: "OPEN", can_send_message: true, candidates: [], messages: [], next_actions: [{ kind: "select_transaction", label: "Chọn GD-01", tx_id: "GD-01" }], confirmation: null }} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Chọn GD-01" }));
    expect(onAction).toHaveBeenCalledWith(expect.objectContaining({ kind: "select_transaction", tx_id: "GD-01" }));
  });

  it("khóa input khi conversation backend đang LOCKED", async () => {
    api.getLatestConversation.mockResolvedValue(policyThread([], false));
    render(<AssistantHubPage />);
    await waitFor(() => expect(screen.getByLabelText("Nhập câu hỏi")).toBeDisabled());
    expect(screen.getByText(/đoạn chat đang chờ xử lý/i)).toBeInTheDocument();
  });
});

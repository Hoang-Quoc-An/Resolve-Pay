import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { ReturnInbox } from "../app/features/wallet/ReturnInbox";
import { decideReturn, getReturns } from "../lib/api";

vi.mock("../lib/session", () => ({ customerSession: { read: () => ({ sessionToken: "recipient" }) } }));
vi.mock("../lib/api", () => ({ getReturns: vi.fn(), decideReturn: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getReturns).mockResolvedValue([{
    ticket_id: "TCK-12", tx_id: "TX-12", amount: 240000, transferred_at: "2026-12-10T01:00:00Z",
    deadline: "2026-12-13T01:00:00Z", reminded: true, state: "AWAITING_RECIPIENT",
  }]);
});

it("asks for confirmation and OTP before sending consent, then refreshes balance", async () => {
  const user = userEvent.setup();
  const refresh = vi.fn();
  vi.mocked(decideReturn).mockResolvedValue({ state: "RETURN_COMPLETED" });
  render(<ReturnInbox refresh={refresh} />);
  await user.click(await screen.findByText("Đồng ý hoàn trả"));
  expect(decideReturn).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText("Mã OTP xác nhận"), "482910");
  await user.click(screen.getByText("Xác nhận hoàn trả"));
  expect(decideReturn).toHaveBeenCalledWith("recipient", "TCK-12", "accept", "482910");
  expect(await screen.findByText("Đã hoàn trả về ví người gửi")).toBeInTheDocument();
  expect(refresh).toHaveBeenCalledOnce();
});

it("allows cancelling a refusal and requires explicit confirmation", async () => {
  const user = userEvent.setup();
  vi.mocked(decideReturn).mockResolvedValue({ state: "RECIPIENT_REJECTED" });
  render(<ReturnInbox refresh={vi.fn()} />);
  await user.click(await screen.findByText("Từ chối"));
  await user.click(screen.getByText("Hủy"));
  expect(decideReturn).not.toHaveBeenCalled();
  await user.click(screen.getByText("Từ chối"));
  await user.click(screen.getByText("Xác nhận từ chối"));
  expect(decideReturn).toHaveBeenCalledWith("recipient", "TCK-12", "reject", undefined);
  expect(await screen.findByText("Bạn đã từ chối")).toBeInTheDocument();
});

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ComplaintForm } from "../app/features/complaints/ComplaintForm";
import type { Transaction } from "../types";

function tx(txId: string, iso: string, amount = 500000): Transaction {
  return {
    txId,
    amount,
    createdAtIso: iso,
    createdAt: new Date(iso).toLocaleString("vi-VN"),
    status: "Thành công",
  };
}

// Ba giao dịch nằm ở ba ngày khác nhau để kiểm tra biên của bộ lọc.
const TRANSACTIONS = [
  tx("GD-THANG-8", "2026-08-20T03:00:00Z"),
  tx("GD-THANG-7", "2026-07-15T03:00:00Z"),
  tx("GD-THANG-6", "2026-06-01T03:00:00Z"),
];

function renderStep2() {
  return render(
    <ComplaintForm
      transactions={TRANSACTIONS}
      maskedPhone="0901•••567"
      onSubmit={vi.fn()}
      onCancel={vi.fn()}
    />,
  );
}

async function goToStep2(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("radio", { name: /chuyển nhầm/i }));
  await user.click(screen.getByRole("button", { name: "Tiếp tục" }));
}

describe("lọc giao dịch theo khoảng ngày", () => {
  it("hiện toàn bộ giao dịch khi chưa lọc", async () => {
    const user = userEvent.setup();
    renderStep2();
    await goToStep2(user);

    expect(screen.getByRole("radio", { name: /GD-THANG-8/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /GD-THANG-7/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /GD-THANG-6/ })).toBeInTheDocument();
    expect(screen.getByText("3 giao dịch gần đây")).toBeInTheDocument();
  });

  it("chỉ giữ giao dịch nằm trong khoảng, tính cả hai ngày biên", async () => {
    const user = userEvent.setup();
    renderStep2();
    await goToStep2(user);

    // Biên dưới đặt đúng ngày của GD-THANG-7 — ngày biên phải được giữ lại.
    await user.type(screen.getByLabelText("Từ ngày"), "2026-07-15");
    await user.type(screen.getByLabelText("Đến ngày"), "2026-08-20");

    expect(screen.getByRole("radio", { name: /GD-THANG-8/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /GD-THANG-7/ })).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /GD-THANG-6/ })).not.toBeInTheDocument();
    expect(screen.getByText("Hiển thị 2/3 giao dịch")).toBeInTheDocument();
  });

  it("giải thích khi khoảng ngày không còn giao dịch nào", async () => {
    const user = userEvent.setup();
    renderStep2();
    await goToStep2(user);

    await user.type(screen.getByLabelText("Từ ngày"), "2026-01-01");
    await user.type(screen.getByLabelText("Đến ngày"), "2026-01-31");

    expect(screen.getByText(/không có giao dịch trong khoảng ngày này/i)).toBeInTheDocument();
    expect(screen.queryByText(/chưa có giao dịch gần đây/i)).not.toBeInTheDocument();
  });

  it("trả lại danh sách đầy đủ sau khi xóa lọc", async () => {
    const user = userEvent.setup();
    renderStep2();
    await goToStep2(user);

    await user.type(screen.getByLabelText("Từ ngày"), "2026-08-01");
    expect(screen.queryByRole("radio", { name: /GD-THANG-6/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Xóa lọc" }));
    expect(screen.getByRole("radio", { name: /GD-THANG-6/ })).toBeInTheDocument();
    expect(screen.getByText("3 giao dịch gần đây")).toBeInTheDocument();
  });

  it("không bỏ chọn giao dịch đã chọn, nhưng nói rõ nó đang bị lọc khuất", async () => {
    const user = userEvent.setup();
    renderStep2();
    await goToStep2(user);

    await user.click(screen.getByRole("radio", { name: /GD-THANG-6/ }));
    await user.type(screen.getByLabelText("Từ ngày"), "2026-08-01");

    expect(screen.getByText(/nằm ngoài khoảng ngày đang lọc/i)).toBeInTheDocument();
    // Vẫn đi tiếp được với giao dịch đã chọn.
    expect(screen.getByRole("button", { name: "Tiếp tục" })).toBeEnabled();
  });
});

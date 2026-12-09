import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SETTLED_STATES, TicketProgress } from "../app/features/tracking/TicketProgress";
import type { TicketSnapshot } from "../types";

function ticket(overrides: Partial<TicketSnapshot> = {}): TicketSnapshot {
  return {
    ticketId: "TCK-1",
    customerId: "cus_882",
    category: "tru_tien_hai_lan",
    classification: "trung_lap_ky_thuat",
    state: "INVESTIGATING",
    stateLabel: "Hệ thống đang tra cứu giao dịch của quý khách.",
    clauseCode: undefined,
    citation: undefined,
    appealCount: 0,
    evidence: [],
    timeline: [],
    proposalId: null,
    responseMessage: null,
    createdAt: "2026-08-14T00:00:00Z",
    updatedAt: "2026-08-14T00:00:00Z",
    ...overrides,
  };
}

describe("câu chữ hiển thị cho khách hàng", () => {
  it("dùng nguyên văn state_label do backend trả về", () => {
    render(<TicketProgress ticket={ticket()} live={false} />);
    expect(
      screen.getByText("Hệ thống đang tra cứu giao dịch của quý khách."),
    ).toBeInTheDocument();
  });

  it("không khẳng định hoàn tiền trước khi thực sự thực thi", () => {
    // Guardrail G1 ở phía giao diện: mọi trạng thái trước EXECUTED đều không
    // được xuất hiện cụm khẳng định đã chi trả.
    const states = [
      "INVESTIGATING",
      "PENDING_APPROVAL",
      "APPROVED",
      "EXECUTING",
      "AWAITING_PARTNER",
      "REJECTED",
    ];

    for (const state of states) {
      const { unmount } = render(
        <TicketProgress
          ticket={ticket({ state, stateLabel: "Yêu cầu của quý khách đang được xử lý." })}
          live={false}
        />,
      );
      expect(document.body.textContent?.toLowerCase()).not.toContain("đã hoàn tiền");
      unmount();
    }
  });

  it("không tự viết câu khẳng định khi backend thiếu state_label", () => {
    render(<TicketProgress ticket={ticket({ stateLabel: undefined })} live={false} />);
    const body = document.body.textContent?.toLowerCase() ?? "";
    expect(body).not.toContain("đã hoàn tiền");
    expect(screen.getByText(/đang được xử lý/i)).toBeInTheDocument();
  });

  it("không hiển thị mã trạng thái kỹ thuật cho khách", () => {
    render(<TicketProgress ticket={ticket({ state: "PENDING_APPROVAL" })} live={false} />);
    expect(document.body.textContent).not.toContain("PENDING_APPROVAL");
  });

  it("giải thích trạng thái chờ đối tác và cho phép khách tự làm mới", async () => {
    const user = userEvent.setup();
    const refresh = vi.fn();
    render(
      <TicketProgress
        ticket={ticket({ state: "AWAITING_PARTNER", updatedAt: "2026-08-15T02:30:00Z" })}
        live={true}
        onRefresh={refresh}
      />,
    );

    expect(screen.getByText(/đang chờ ngân hàng đối tác đối soát/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /làm mới trạng thái/i }));
    expect(refresh).toHaveBeenCalledOnce();
  });
});

describe("tiến trình từng bước", () => {
  it("hiện bước đã tiếp nhận cùng các bước engine đã hoàn tất", () => {
    render(
      <TicketProgress
        ticket={ticket({
          timeline: [
            {
              timestamp: "2026-08-14T00:00:01Z",
              action: "tool.check_duplicate_transaction",
            },
          ],
        })}
        live={false}
      />,
    );

    expect(screen.getByText("Đã tiếp nhận khiếu nại")).toBeInTheDocument();
    expect(screen.getByText("So khớp giao dịch trùng")).toBeInTheDocument();
  });

  it("diễn giải bước bằng ngôn ngữ khách hàng, không dùng output kỹ thuật", () => {
    render(
      <TicketProgress
        ticket={ticket({
          timeline: [
            {
              timestamp: "2026-08-14T00:00:01Z",
              action: "tool.check_duplicate_transaction",
            },
          ],
        })}
        live={false}
      />,
    );

    expect(screen.getByText(/hệ thống đã hoàn tất so khớp/i)).toBeInTheDocument();
  });

  it("giấu bước ghi chép nội bộ của engine khỏi cổng khách hàng", () => {
    // Backend đổ nguyên nhật ký vào `timeline`. Những bước chỉ phục vụ việc
    // dựng lại quyết định không được lọt ra màn hình khách.
    render(
      <TicketProgress
        ticket={ticket({
          timeline: [
            {
              timestamp: "2026-08-14T00:00:01Z",
              action: "decision_trace",
              toolName: null,
            },
            {
              timestamp: "2026-08-14T00:00:02Z",
              action: "classification",
            },
          ],
        })}
        live={false}
      />,
    );

    const body = document.body.textContent ?? "";
    expect(body).not.toContain("decision_trace");
    expect(body).not.toContain("classification");
  });

  it("không lặp lại bước tiếp nhận đã dựng sẵn ở đầu danh sách", () => {
    render(
      <TicketProgress
        ticket={ticket({
          timeline: [
            {
              timestamp: "2026-08-14T00:00:01Z",
              action: "CREATE_TICKET",
            },
          ],
        })}
        live={false}
      />,
    );

    expect(screen.getAllByText("Đã tiếp nhận khiếu nại")).toHaveLength(1);
  });

  it("diễn giải bước lập phương án và chờ duyệt bằng tiếng Việt", () => {
    render(
      <TicketProgress
        ticket={ticket({
          state: "PENDING_APPROVAL",
          timeline: [
            {
              timestamp: "2026-08-14T00:00:01Z",
              action: "tool.propose_resolution",
            },
            {
              timestamp: "2026-08-14T00:00:02Z",
              action: "tool.request_human_approval",
            },
          ],
        })}
        live={false}
      />,
    );

    expect(screen.getByText("Lập phương án xử lý")).toBeInTheDocument();
    expect(screen.getByText("Chuyển chuyên viên phê duyệt")).toBeInTheDocument();
  });

  it("hiện bước đang chạy khi chưa có kết quả cuối", () => {
    render(<TicketProgress ticket={ticket({ state: "INVESTIGATING" })} live />);
    expect(screen.getByText("Đang tiếp tục xử lý")).toBeInTheDocument();
    expect(screen.getByText(/đang cập nhật/i)).toBeInTheDocument();
  });

  it("dừng báo đang cập nhật khi ticket đã có kết quả", () => {
    render(<TicketProgress ticket={ticket({ state: "EXECUTED" })} live />);
    expect(screen.queryByText(/đang cập nhật/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Đang tiếp tục xử lý")).not.toBeInTheDocument();
  });
});

describe("chỗ cho hành động điều hướng", () => {
  it("xếp footer ngay dưới khung tiến trình, không nằm trong cột thông tin", () => {
    render(
      <TicketProgress ticket={ticket()} live={false} footer={<button>Về trang chủ</button>} />,
    );

    const action = screen.getByRole("button", { name: "Về trang chủ" });
    const slot = action.closest(".tracking-footer");
    expect(slot).not.toBeNull();
    // Cùng lưới với khung tiến trình, và là anh em của nó — không lồng trong <aside>.
    expect(slot?.parentElement).toHaveClass("tracking-layout");
    expect(action.closest("aside")).toBeNull();
  });

  it("không dựng ô trống khi trang không truyền footer", () => {
    const { container } = render(<TicketProgress ticket={ticket()} live={false} />);
    expect(container.querySelector(".tracking-footer")).toBeNull();
  });
});

describe("khiếu nại lại", () => {
  it("cho gửi đề nghị xem xét lại khi bị từ chối và còn lượt", async () => {
    const onAppeal = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(
      <TicketProgress
        ticket={ticket({ state: "REJECTED", appealCount: 0 })}
        live={false}
        onAppeal={onAppeal}
      />,
    );

    await user.click(screen.getByRole("button", { name: /gửi đề nghị xem xét lại/i }));
    expect(onAppeal).toHaveBeenCalledTimes(1);
  });

  it("ẩn nút và giải thích khi đã dùng hết lượt", () => {
    render(
      <TicketProgress
        ticket={ticket({ state: "REJECTED", appealCount: 1 })}
        live={false}
        onAppeal={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button", { name: /gửi đề nghị xem xét lại/i })).not.toBeInTheDocument();
    expect(screen.getByText(/đã sử dụng lượt đề nghị xem xét lại/i)).toBeInTheDocument();
  });

  it("không mời khiếu nại lại khi ticket chưa bị từ chối", () => {
    render(
      <TicketProgress ticket={ticket({ state: "PENDING_APPROVAL" })} live={false} onAppeal={vi.fn()} />,
    );

    expect(screen.queryByRole("button", { name: /gửi đề nghị xem xét lại/i })).not.toBeInTheDocument();
  });
});

describe("căn cứ chính sách", () => {
  it("hiện trích dẫn dành cho khách khi có", () => {
    render(
      <TicketProgress
        ticket={ticket({ clauseCode: "SOP-DUP-INTERNAL", citation: "Giao dịch thừa sẽ được hoàn lại." })}
        live={false}
      />,
    );

    expect(screen.getByText("SOP-DUP-INTERNAL")).toBeInTheDocument();
    expect(screen.getByText(/giao dịch thừa sẽ được hoàn lại/i)).toBeInTheDocument();
  });

  it("bỏ hẳn khối căn cứ khi backend chưa gắn trích dẫn", () => {
    render(<TicketProgress ticket={ticket()} live={false} />);
    expect(screen.queryByText(/căn cứ áp dụng/i)).not.toBeInTheDocument();
  });
});

describe("SETTLED_STATES", () => {
  it("phủ mọi trạng thái kết thúc để polling dừng đúng lúc", () => {
    for (const state of ["NO_ACTION_NEEDED", "EXECUTED", "REJECTED", "CLOSED", "EXECUTION_FAILED"]) {
      expect(SETTLED_STATES.has(state)).toBe(true);
    }
    expect(SETTLED_STATES.has("INVESTIGATING")).toBe(false);
    expect(SETTLED_STATES.has("PENDING_APPROVAL")).toBe(false);
  });
});

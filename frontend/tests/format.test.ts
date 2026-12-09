import { describe, expect, it } from "vitest";
import {
  actorKind,
  CLASSIFICATION_LABEL,
  describeAction,
  formatCountdown,
  formatDateTime,
  formatMoney,
  PROPOSAL_STATUS_LABEL,
} from "../lib/format";

describe("formatMoney", () => {
  it("định dạng theo quy ước Việt Nam", () => {
    expect(formatMoney(3200000)).toBe("3.200.000đ");
    expect(formatMoney(0)).toBe("0đ");
  });

  it("làm tròn về số nguyên đồng", () => {
    expect(formatMoney(1500.6)).toBe("1.501đ");
  });
});

describe("formatCountdown", () => {
  const now = new Date("2026-08-14T10:00:00Z").getTime();

  it("đếm ngược khi còn hạn", () => {
    const result = formatCountdown("2026-08-14T14:30:00Z", now);
    expect(result.label).toBe("Còn 4 giờ 30 phút");
    expect(result.overdue).toBe(false);
  });

  it("đánh dấu quá hạn kèm khoảng đã trễ", () => {
    const result = formatCountdown("2026-08-14T08:00:00Z", now);
    expect(result.overdue).toBe(true);
    expect(result.label).toContain("Quá hạn");
  });

  it("đánh dấu gấp khi còn dưới bốn giờ", () => {
    expect(formatCountdown("2026-08-14T12:00:00Z", now).urgent).toBe(true);
    expect(formatCountdown("2026-08-14T20:00:00Z", now).urgent).toBe(false);
  });

  it("dùng đơn vị ngày cho hạn xa", () => {
    expect(formatCountdown("2026-08-17T13:00:00Z", now).label).toBe("Còn 3 ngày 3 giờ");
  });

  it("không vỡ khi thiếu hạn hoặc hạn không hợp lệ", () => {
    expect(formatCountdown(null, now).label).toBe("Không đặt hạn");
    expect(formatCountdown("không-phải-ngày", now).label).toBe("Không đặt hạn");
  });
});

describe("describeAction", () => {
  it("ưu tiên nhãn tool khi có tên tool", () => {
    expect(describeAction("tool_call", "check_duplicate_transaction")).toBe(
      "So khớp giao dịch trùng",
    );
  });

  it("tách được tên tool từ action dạng tool.*", () => {
    expect(describeAction("tool.get_transaction_status")).toBe("Kiểm tra trạng thái giao dịch");
  });

  it("dịch action nghiệp vụ sang câu chữ đọc được", () => {
    expect(describeAction("CREATE_TICKET")).toBe("Tiếp nhận khiếu nại");
  });

  it("giữ nguyên action lạ thay vì hiển thị rỗng", () => {
    expect(describeAction("SOMETHING_NEW")).toBe("SOMETHING_NEW");
    expect(describeAction("tool.unknown_tool")).toBe("unknown_tool");
  });
});

describe("actorKind", () => {
  it("phân loại đúng từng nhóm tác nhân", () => {
    expect(actorKind("AI_AGENT")).toBe("Trợ lý AI");
    expect(actorKind("SYSTEM")).toBe("Hệ thống");
    expect(actorKind("cus_882")).toBe("Khách hàng");
    expect(actorKind("CUSTOMER")).toBe("Khách hàng");
    expect(actorKind("nv_103")).toBe("Nhân viên");
  });
});

describe("formatDateTime", () => {
  it("trả dấu gạch khi thiếu giá trị", () => {
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime(undefined)).toBe("—");
  });

  it("giữ nguyên chuỗi khi không parse được thay vì hiện Invalid Date", () => {
    expect(formatDateTime("chuỗi-bất-kỳ")).toBe("chuỗi-bất-kỳ");
  });
});

describe("bảng nhãn", () => {
  it("phủ hết trạng thái đề xuất mà backend có thể trả về", () => {
    const statuses = [
      "DRAFT",
      "AWAITING_APPROVAL",
      "AWAITING_SECOND_APPROVAL",
      "APPROVED",
      "EXECUTING",
      "EXECUTED",
      "REJECTED",
      "INVESTIGATING",
      "EXECUTION_FAILED",
    ] as const;
    for (const status of statuses) {
      expect(PROPOSAL_STATUS_LABEL[status]).toBeTruthy();
    }
  });

  it("chỉ trạng thái EXECUTED mới được nói đã hoàn tiền", () => {
    // Guardrail G1: câu chữ khẳng định hoàn tiền không được xuất hiện sớm.
    for (const [status, label] of Object.entries(PROPOSAL_STATUS_LABEL)) {
      if (status !== "EXECUTED") {
        expect(label.toLowerCase()).not.toContain("đã hoàn tiền");
      }
    }
  });

  it("dịch phân loại điều tra sang tiếng Việt đọc được", () => {
    expect(CLASSIFICATION_LABEL.trung_lap_ky_thuat).toBe("Trùng lặp kỹ thuật");
  });
});

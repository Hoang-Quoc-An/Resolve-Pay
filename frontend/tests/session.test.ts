import { describe, expect, it, vi } from "vitest";
import { customerSession, staffSession, subscribeToSessions } from "../lib/session";
import type { CustomerSession, StaffSession } from "../types";

const future = () => new Date(Date.now() + 60_000).toISOString();
const past = () => new Date(Date.now() - 60_000).toISOString();

function customer(expiresAt: string): CustomerSession {
  return {
    customerId: "cus_882",
    sessionToken: "tok",
    expiresAt,
    accountId: "acc_882",
    phoneNumber: "0901234567",
  };
}

function staff(expiresAt: string): StaffSession {
  return {
    approverId: "nv_103",
    fullName: "Le Van L3",
    role: "staff_l3",
    tier: "L3",
    roleLevel: 3,
    sessionToken: "tok",
    expiresAt,
  };
}

describe("phiên khách hàng", () => {
  it("giữ lại phiên còn hạn qua các lần đọc", () => {
    customerSession.write(customer(future()));
    expect(customerSession.read()?.customerId).toBe("cus_882");
  });

  it("bỏ phiên đã hết hạn thay vì trả token chết", () => {
    customerSession.write(customer(past()));
    expect(customerSession.read()).toBeNull();
  });

  it("dọn luôn bản ghi hết hạn khỏi bộ nhớ", () => {
    customerSession.write(customer(past()));
    customerSession.read();
    expect(window.sessionStorage.getItem("resolvepay.customer-session")).toBeNull();
  });

  it("bỏ dữ liệu hỏng thay vì ném lỗi ra giao diện", () => {
    window.sessionStorage.setItem("resolvepay.customer-session", "{không phải json");
    expect(customerSession.read()).toBeNull();
  });

  it("xóa phiên khi đăng xuất", () => {
    customerSession.write(customer(future()));
    customerSession.clear();
    expect(customerSession.read()).toBeNull();
  });
});

describe("phiên nhân viên", () => {
  it("tách biệt với phiên khách hàng", () => {
    customerSession.write(customer(future()));
    expect(staffSession.read()).toBeNull();

    staffSession.write(staff(future()));
    customerSession.clear();
    expect(staffSession.read()?.approverId).toBe("nv_103");
  });

  it("giữ nguyên cấp thẩm quyền đã đăng nhập", () => {
    staffSession.write(staff(future()));
    expect(staffSession.read()?.roleLevel).toBe(3);
  });
});

describe("thông báo thay đổi phiên", () => {
  it("gọi subscriber khi ghi và khi xóa", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeToSessions(listener);

    customerSession.write(customer(future()));
    expect(listener).toHaveBeenCalledTimes(1);

    customerSession.clear();
    expect(listener).toHaveBeenCalledTimes(2);

    unsubscribe();
    staffSession.write(staff(future()));
    expect(listener).toHaveBeenCalledTimes(2);
  });
});

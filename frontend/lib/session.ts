"use client";

import type { CustomerSession, StaffSession } from "../types";

/**
 * Phiên đăng nhập được giữ trong sessionStorage nên tải lại trang không mất
 * trạng thái, và đóng tab là kết thúc phiên. Token backend đã có hạn riêng;
 * mọi bản ghi hết hạn đều bị bỏ khi đọc.
 */
const CUSTOMER_KEY = "resolvepay.customer-session";
const STAFF_KEY = "resolvepay.staff-session";

function read<T extends { expiresAt: string }>(key: string): T | null {
  if (typeof window === "undefined") return null;
  const raw = window.sessionStorage.getItem(key);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as T;
    if (new Date(parsed.expiresAt).getTime() <= Date.now()) {
      window.sessionStorage.removeItem(key);
      return null;
    }
    return parsed;
  } catch {
    window.sessionStorage.removeItem(key);
    return null;
  }
}

function write(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(key, JSON.stringify(value));
}

function clear(key: string): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(key);
}

/** Các component đang mở đăng ký ở đây để cùng cập nhật khi phiên đổi. */
const subscribers = new Set<() => void>();

export function subscribeToSessions(listener: () => void): () => void {
  subscribers.add(listener);
  return () => subscribers.delete(listener);
}

function publish() {
  subscribers.forEach((listener) => listener());
}

export const customerSession = {
  read: () => read<CustomerSession>(CUSTOMER_KEY),
  write: (session: CustomerSession) => {
    write(CUSTOMER_KEY, session);
    publish();
  },
  clear: () => {
    clear(CUSTOMER_KEY);
    publish();
  },
};

export const staffSession = {
  read: () => read<StaffSession>(STAFF_KEY),
  write: (session: StaffSession) => {
    write(STAFF_KEY, session);
    publish();
  },
  clear: () => {
    clear(STAFF_KEY);
    publish();
  },
};

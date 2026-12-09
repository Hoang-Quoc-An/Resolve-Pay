"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { customerSession, staffSession, subscribeToSessions } from "./session";
import type { CustomerSession, StaffSession } from "../types";

/* ---------------------------------------------------------------- sessions */

function subscribe(listener: () => void) {
  const unsubscribe = subscribeToSessions(listener);
  window.addEventListener("storage", listener);
  return () => {
    unsubscribe();
    window.removeEventListener("storage", listener);
  };
}

/**
 * sessionStorage không tồn tại khi render trên server, nên snapshot phải được
 * cache: `useSyncExternalStore` yêu cầu cùng một tham chiếu cho tới khi dữ liệu
 * thật sự đổi, nếu không React sẽ render lại vô hạn.
 */
function cachedSnapshot<T>(read: () => T | null) {
  let cache: T | null = null;
  let serialized: string | null = null;

  return () => {
    const next = read();
    const nextSerialized = next ? JSON.stringify(next) : null;
    if (nextSerialized !== serialized) {
      serialized = nextSerialized;
      cache = next;
    }
    return cache;
  };
}

const customerSnapshot = cachedSnapshot(() => customerSession.read());
const staffSnapshot = cachedSnapshot(() => staffSession.read());
const serverSnapshot = () => null;

/** Phiên khách hàng hiện tại. `undefined` nghĩa là chưa đọc xong phía client. */
export function useCustomerSession(): CustomerSession | null {
  return useSyncExternalStore(subscribe, customerSnapshot, serverSnapshot);
}

export function useStaffSession(): StaffSession | null {
  return useSyncExternalStore(subscribe, staffSnapshot, serverSnapshot);
}

/** Trạng thái "đã chạy trên client" — dùng để phân biệt chưa đăng nhập với chưa đọc. */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
}

/* -------------------------------------------------------------- async data */

export interface AsyncData<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/**
 * Nạp dữ liệu từ backend cho một client component.
 *
 * `loader` phải được bọc trong `useCallback`. Hook tự bỏ qua kết quả của các lần
 * gọi đã cũ để tránh nội dung nhấp nháy khi tham số đổi nhanh.
 */
export function useAsyncData<T>(loader: (() => Promise<T>) | null): AsyncData<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(true);
  const requestId = useRef(0);

  // `run` không đụng tới state một cách đồng bộ: mọi setState đều nằm sau `await`.
  // Nhờ vậy lần nạp đầu tiên trong effect không tạo ra render dây chuyền.
  const run = useCallback(async () => {
    if (!loader) return;
    const current = ++requestId.current;
    try {
      const result = await loader();
      if (current !== requestId.current) return;
      setData(result);
      setError(null);
    } catch (err) {
      if (current !== requestId.current) return;
      setError(err instanceof Error ? err.message : "Không tải được dữ liệu.");
    } finally {
      if (current === requestId.current) setPending(false);
    }
  }, [loader]);

  const reload = useCallback(async () => {
    setPending(true);
    await run();
  }, [run]);

  useEffect(() => {
    // Nạp dữ liệu từ backend là việc đồng bộ với một hệ thống bên ngoài — đúng
    // mục đích của effect. Rule không phân biệt được setState sau `await` với
    // render dây chuyền, nên ngoại lệ được khoanh đúng một chỗ duy nhất này;
    // mọi màn hình khác đều gọi qua `useAsyncData` nên không cần tự tắt rule.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void run();
  }, [run]);

  // Suy ra thay vì lưu: khi chưa có loader thì không có gì đang chạy.
  return { data, error, loading: loader !== null && pending, reload };
}

/** Chạy `tick` theo chu kỳ, chỉ khi tab đang hiển thị. */
export function useInterval(tick: () => void, intervalMs: number | null): void {
  const saved = useRef(tick);

  useEffect(() => {
    saved.current = tick;
  }, [tick]);

  useEffect(() => {
    if (intervalMs === null) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") saved.current();
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
}

/** Đồng hồ dùng chung cho các bộ đếm ngược SLA. */
export function useNow(intervalMs = 30000): number {
  const [now, setNow] = useState(() => Date.now());
  useInterval(() => setNow(Date.now()), intervalMs);
  return now;
}

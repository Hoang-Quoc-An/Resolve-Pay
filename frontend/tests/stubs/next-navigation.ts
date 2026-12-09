import { vi } from "vitest";

/**
 * Bản thay thế cho `next/navigation` khi chạy test.
 *
 * `next/navigation` là shim do plugin vinext ánh xạ lúc build, nên vitest không
 * tự resolve được. `vitest.config.ts` trỏ alias sang file này để component nhập
 * bình thường mà không cần ngữ cảnh router thật.
 */
export const push = vi.fn();
export const replace = vi.fn();
export const back = vi.fn();
export const refresh = vi.fn();
export const prefetch = vi.fn();

let pathname = "/";
let params: Record<string, string> = {};
let searchParams = new URLSearchParams();

export function useRouter() {
  return { push, replace, back, refresh, prefetch };
}

export function usePathname() {
  return pathname;
}

export function useParams() {
  return params;
}

export function useSearchParams() {
  return searchParams;
}

/** Đặt ngữ cảnh điều hướng cho một bài test cụ thể. */
export function setNavigation(next: {
  pathname?: string;
  params?: Record<string, string>;
  search?: string;
}): void {
  if (next.pathname !== undefined) pathname = next.pathname;
  if (next.params !== undefined) params = next.params;
  if (next.search !== undefined) searchParams = new URLSearchParams(next.search);
}

export function resetNavigation(): void {
  pathname = "/";
  params = {};
  searchParams = new URLSearchParams();
  [push, replace, back, refresh, prefetch].forEach((spy) => spy.mockClear());
}

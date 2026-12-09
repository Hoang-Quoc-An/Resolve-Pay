import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { push, replace, resetNavigation } from "./stubs/next-navigation";

// `next/navigation` được trỏ alias sang tests/stubs/next-navigation trong
// vitest.config.ts; component nhập bình thường mà không cần router thật.
export const routerMock = { push, replace };

beforeEach(() => {
  window.sessionStorage.clear();
  resetNavigation();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

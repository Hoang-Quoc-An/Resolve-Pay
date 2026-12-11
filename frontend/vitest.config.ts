import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

/**
 * Cấu hình test tách khỏi vite.config.ts: bộ test không cần plugin vinext hay
 * Cloudflare, và nạp chúng vào sẽ kéo theo runtime worker không chạy trong jsdom.
 *
 * JSX được biên dịch bằng esbuild với runtime tự động thay vì plugin React —
 * plugin đó kéo theo bản vite riêng và gây xung đột kiểu với vite của dự án.
 */
export default defineConfig({
  esbuild: { jsx: "automatic" },
  resolve: {
    alias: {
      // Shim của vinext chỉ được ánh xạ bởi plugin lúc build; test trỏ thẳng
      // sang bản thay thế để component nhập được mà không cần router thật.
      "next/navigation": fileURLToPath(new URL("./tests/stubs/next-navigation.ts", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./tests/setup.tsx"],
    include: ["tests/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["lib/**/*.ts", "app/**/*.tsx"],
      exclude: ["**/*.d.ts", "app/layout.tsx"],
      reporter: ["text", "lcov"],
    },
  },
});

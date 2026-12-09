export { DryRunPanel } from "./DryRunPanel";

/**
 * Màn chạy thử điều tra là điểm vào nội bộ, luôn tắt ở môi trường thật.
 * Cờ được đọc lúc build vì `NEXT_PUBLIC_*` được nhúng vào bundle.
 */
export const DRY_RUN_ENABLED = process.env.NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE === "true";

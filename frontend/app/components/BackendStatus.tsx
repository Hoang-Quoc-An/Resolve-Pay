"use client";

import { useEffect, useState } from "react";
import { checkBackend } from "../../lib/api";
import type { BackendState } from "../../types";

const POLL_INTERVAL_MS = 15000;

/** Theo dõi /health để giao diện nói rõ khi máy chủ chưa sẵn sàng. */
export function useBackendState(): BackendState {
  const [state, setState] = useState<BackendState>("checking");

  useEffect(() => {
    let active = true;

    const probe = () => {
      checkBackend().then((online) => {
        if (active) setState(online ? "online" : "offline");
      });
    };

    probe();
    const timer = window.setInterval(probe, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return state;
}

export function BackendIndicator({ state }: { state: BackendState }) {
  const label =
    state === "checking"
      ? "Đang kiểm tra kết nối"
      : state === "online"
        ? "Hệ thống hoạt động"
        : "Mất kết nối máy chủ";

  return (
    <div className="backend-indicator" aria-live="polite">
      <span className={`status-dot status-${state}`} aria-hidden="true" />
      <span className="backend-label">{label}</span>
    </div>
  );
}

export function OfflineNotice() {
  return (
    <div className="alert alert-warning offline-notice" role="alert">
      <strong>Chưa kết nối được máy chủ xử lý</strong>
      <span>
        Không thể tải hoặc gửi dữ liệu lúc này. Nếu bạn đang chạy hệ thống trên máy cá nhân, hãy khởi
        động dịch vụ backend rồi tải lại trang.
      </span>
    </div>
  );
}

"use client";

import { AppLink } from "./components/AppLink";
import { useEffect } from "react";

/**
 * Ranh giới lỗi toàn cục. Người dùng nhận một trang có lối thoát rõ ràng thay vì
 * màn hình trắng; chi tiết kỹ thuật chỉ đi vào console cho người vận hành.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Lỗi không bắt được ở giao diện:", error);
  }, [error]);

  return (
    <div className="portal">
      <main className="portal-main">
        <div className="page page-narrow status-page">
          <span className="eyebrow">Sự cố giao diện</span>
          <h1>Trang gặp sự cố khi hiển thị</h1>
          <p>
            Yêu cầu của bạn không bị mất. Hãy thử tải lại; nếu vẫn lỗi, quay về trang chủ và tra cứu
            bằng mã yêu cầu.
          </p>
          {error.digest ? <p className="muted-note">Mã sự cố: {error.digest}</p> : null}
          <div className="hero-actions">
            <button type="button" className="button button-primary" onClick={reset}>
              Thử lại
            </button>
            <AppLink className="button button-secondary" href="/">
              Về trang chủ
            </AppLink>
          </div>
        </div>
      </main>
    </div>
  );
}

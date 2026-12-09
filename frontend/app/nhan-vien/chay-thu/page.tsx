"use client";

import { StaffShell } from "../../components/StaffShell";
import { Alert } from "../../components/ui";
import { DryRunPanel, DRY_RUN_ENABLED } from "../../features/investigation";

/**
 * S10 · Chạy thử điều tra — điểm vào nội bộ, không dành cho khách hàng.
 *
 * Ẩn sau cờ ở cả hai phía: giao diện không hiện màn khi
 * `NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE` tắt, và backend trả 404 khi
 * `ENABLE_DEBUG_INVESTIGATE` tắt. Cả hai mặc định tắt ở production.
 */
export default function DryRunPage() {
  return (
    <StaffShell>
      {() => (
        <div className="page">
          <div className="page-heading">
            <div>
              <span className="eyebrow">Nội bộ · S10</span>
              <h1>Chạy thử điều tra</h1>
              <p>
                Chạy hệ điều tra tự động trên một giao dịch bất kỳ để kiểm chứng nhánh phân loại, không
                đi qua bước tiếp nhận khiếu nại.
              </p>
            </div>
          </div>

          {DRY_RUN_ENABLED ? (
            <DryRunPanel />
          ) : (
            <Alert tone="warning" title="Màn hình này đang tắt">
              Đặt <code>NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE=true</code> cho giao diện và{" "}
              <code>ENABLE_DEBUG_INVESTIGATE=true</code> cho máy chủ, sau đó khởi động lại cả hai.
              Cờ luôn để tắt ở môi trường thật.
            </Alert>
          )}
        </div>
      )}
    </StaffShell>
  );
}

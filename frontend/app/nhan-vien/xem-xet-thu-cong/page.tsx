"use client";

import { useCallback } from "react";
import { getManualReviewComplaints } from "../../../lib/api";
import { useAsyncData, useInterval, useNow } from "../../../lib/hooks";
import type { StaffSession } from "../../../types";
import { OfflineNotice, useBackendState } from "../../components/BackendStatus";
import { StaffShell } from "../../components/StaffShell";
import { Alert, Button, Skeleton } from "../../components/ui";
import { ComplaintTable } from "../../features/complaints/ComplaintTable";

const REFRESH_INTERVAL_MS = 20000;

function ManualReviewView({ session }: { session: StaffSession }) {
  const backendState = useBackendState();
  const now = useNow();

  const load = useCallback(
    () => getManualReviewComplaints(session.sessionToken),
    [session.sessionToken],
  );
  const { data, error, loading, reload } = useAsyncData(load);
  useInterval(() => void reload(), REFRESH_INTERVAL_MS);

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Xem xét thủ công · S8</span>
          <h1>Ca cần chuyên viên xử lý trực tiếp</h1>
          <p>
            Những yêu cầu hệ thống đã dừng và chờ người quyết định: chờ phân loại, quá hạn đối soát,
            nghi vấn gian lận, và lệnh chuyển tiền thất bại sau các lần thử lại có kiểm soát.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void reload()} loading={loading && !!data}>
          Làm mới
        </Button>
      </div>

      {backendState === "offline" ? <OfflineNotice /> : null}

      {data && !data.canSeeFraudCases ? (
        <Alert tone="info">
          Hồ sơ nghi vấn gian lận chỉ hiển thị cho cấp L4 và bộ phận an ninh. Thẩm quyền hiện tại của
          bạn là {session.tier}.
        </Alert>
      ) : null}

      {error ? <Alert>{error}</Alert> : null}

      {loading && !data ? (
        <Skeleton lines={5} />
      ) : (
        <ComplaintTable
          items={data?.complaints ?? []}
          now={now}
          emptyTitle="Không có ca nào chờ xử lý trực tiếp"
          emptyDescription="Mọi yêu cầu đang được hệ điều tra xử lý tự động hoặc đã có kết quả."
        />
      )}
    </div>
  );
}

export default function ManualReviewPage() {
  return <StaffShell>{(session) => <ManualReviewView session={session} />}</StaffShell>;
}

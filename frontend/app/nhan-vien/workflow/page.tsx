"use client";

import { useCallback, useMemo } from "react";
import { AppLink } from "../../components/AppLink";
import { StaffShell } from "../../components/StaffShell";
import { Alert, Badge, Button, Card, Skeleton, StatCard } from "../../components/ui";
import { getWorkflowVersions } from "../../../lib/api";
import { formatDateTime, workflowStatusLabel } from "../../../lib/format";
import { useAsyncData, useInterval } from "../../../lib/hooks";
import type { StaffSession, WorkflowVersion } from "../../../types";

const REFRESH_INTERVAL_MS = 15000;

export default function WorkflowListPage() {
  return <StaffShell>{(session) => <WorkflowListView session={session} />}</StaffShell>;
}

export function WorkflowListView({ session }: { session: StaffSession }) {
  const filterCategory = "all";

  const loadVersions = useCallback(async (): Promise<WorkflowVersion[]> => {
    return getWorkflowVersions(session.sessionToken);
  }, [session.sessionToken]);

  const { data, error, loading, reload } = useAsyncData(loadVersions);
  useInterval(() => void reload(), REFRESH_INTERVAL_MS);

  const versions: WorkflowVersion[] = useMemo(() => data ?? [], [data]);

  const visibleVersions = useMemo(() => {
    if (filterCategory === "all") return versions;
    return versions.filter((v) => v.workflowId === filterCategory);
  }, [versions, filterCategory]);

  const activeCount = versions.filter((v) => v.status === "ACTIVE").length;
  const pendingCount = versions.filter((v) => v.status === "AWAITING_SIGNATURES").length;
  const draftCount = versions.filter((v) => v.status === "DRAFT" || v.status === "DRY_RUN_DONE").length;

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Quản trị Hệ thống • S11</span>
          <h1>Quản lý phiên bản quy trình</h1>
          <p>
            Cấu hình luồng xử lý và tham số vận hành có thể thay đổi mà không cần triển khai lại.
            Mọi thay đổi đều phải đi qua bước chạy thử kiểm định và đủ 2 chữ ký mới được kích hoạt.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <AppLink href="/nhan-vien/workflow/tham-so">
            <Button variant="secondary">Cấu hình tham số cấp L3</Button>
          </AppLink>
          <Button variant="secondary" onClick={() => void reload()} loading={loading && !!data}>
            Làm mới
          </Button>
        </div>
      </div>

      <div className="stat-grid">
        <StatCard label="Đang chạy" value={activeCount} tone="success" />
        <StatCard label="Chờ 2 chữ ký duyệt" value={pendingCount} tone="warn" />
        <StatCard label="Bản nháp / đã chạy thử" value={draftCount} tone="neutral" />
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      <Card title="Danh sách phiên bản quy trình">
        {loading && !data ? (
          <Skeleton lines={5} />
        ) : visibleVersions.length === 0 ? (
          <p className="subtle" style={{ textAlign: "center", padding: "2rem" }}>
            Chưa có phiên bản quy trình nào được khởi tạo.
          </p>
        ) : (
          <div className="table-wrapper">
            <table className="table" data-testid="workflow-versions-table">
              <thead>
                <tr>
                  <th>Mã phiên bản</th>
                  <th>Danh mục</th>
                  <th>Trạng thái</th>
                  <th>Người soạn</th>
                  <th>Tiến độ chữ ký</th>
                  <th>Cờ cảnh báo</th>
                  <th>Thời điểm</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {visibleVersions.map((v) => {
                  const sigCount = v.signatures?.length ?? 0;
                  const hasRedFlag = v.dryRunReport?.blockingFlags && v.dryRunReport.blockingFlags.length > 0;
                  const hasOrangeFlag = v.dryRunReport?.warningFlags && v.dryRunReport.warningFlags.length > 0;

                  return (
                    <tr key={v.versionId}>
                      <td>
                        <strong>{v.versionId}</strong>
                        {v.contentHash && (
                          <span className="subtle" style={{ display: "block", fontSize: "0.75rem" }}>
                            Mã băm: {v.contentHash.slice(0, 8)}
                          </span>
                        )}
                      </td>
                      <td>
                        <span style={{ fontFamily: "monospace" }}>{v.workflowId}</span> (v{v.version})
                      </td>
                      <td>
                        <Badge
                          tone={
                            v.status === "ACTIVE"
                              ? "success"
                              : v.status === "AWAITING_SIGNATURES"
                              ? "warn"
                              : v.status === "INVALID" || v.status === "ARCHIVED"
                              ? "danger"
                              : "neutral"
                          }
                        >
                          {workflowStatusLabel(v.status)}
                        </Badge>
                      </td>
                      <td>{v.authoredBy}</td>
                      <td>
                        {v.status === "AWAITING_SIGNATURES" ? (
                          <span>
                            <strong>{sigCount}/2</strong> chữ ký
                          </span>
                        ) : v.status === "ACTIVE" ? (
                          <span className="subtle">Đã kích hoạt</span>
                        ) : (
                          <span className="subtle">—</span>
                        )}
                      </td>
                      <td>
                        {hasRedFlag ? (
                          <Badge tone="error">CỜ ĐỎ CHẶN</Badge>
                        ) : hasOrangeFlag ? (
                          <Badge tone="warn">CỜ CAM (CẦN L4)</Badge>
                        ) : (
                          <span className="subtle">An toàn</span>
                        )}
                      </td>
                      <td>
                        <span style={{ fontSize: "0.85rem" }}>
                          {v.activatedAt
                            ? `Kích hoạt: ${formatDateTime(v.activatedAt)}`
                            : v.createdAt
                            ? `Tạo: ${formatDateTime(v.createdAt)}`
                            : "—"}
                        </span>
                      </td>
                      <td>
                        <AppLink href={`/nhan-vien/workflow/${v.versionId}/duyet`}>
                          <Button variant="secondary" size="sm">
                            Xem & Duyệt
                          </Button>
                        </AppLink>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

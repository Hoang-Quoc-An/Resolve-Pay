"use client";

import { useParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { AppLink } from "../../../../components/AppLink";
import { StaffShell } from "../../../../components/StaffShell";
import { Alert, Badge, Button, Card, Skeleton } from "../../../../components/ui";
import {
  activateWorkflowVersion,
  approveWorkflowVersion,
  getWorkflowVersionDetail,
  rollbackWorkflowVersion,
} from "../../../../../lib/api";
import { formatDateTime, roleLabel, workflowFlagLabel, workflowStatusLabel } from "../../../../../lib/format";
import { useAsyncData } from "../../../../../lib/hooks";
import type { StaffSession, WorkflowVersion } from "../../../../../types";

export default function WorkflowApprovalPage() {
  const params = useParams();
  const versionId = String(params?.versionId || "");

  return (
    <StaffShell>
      {(session) => <WorkflowApprovalView versionId={versionId} session={session} />}
    </StaffShell>
  );
}

export function WorkflowApprovalView({
  versionId,
  session,
}: {
  versionId: string;
  session: StaffSession;
}) {
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const loadDetail = useCallback(async (): Promise<WorkflowVersion> => {
    return getWorkflowVersionDetail(versionId, session.sessionToken);
  }, [versionId, session.sessionToken]);

  const { data: version, error, loading, reload } = useAsyncData(loadDetail);

  // Checks & Permissions
  const isAuthor = useMemo(() => {
    if (!version) return false;
    return (
      version.authoredBy === session.approverId ||
      version.changeRequest?.submittedBy === session.approverId
    );
  }, [version, session.approverId]);

  const hasSigned = useMemo(() => {
    if (!version || !version.signatures) return false;
    return version.signatures.some((s) => s.approverId === session.approverId);
  }, [version, session.approverId]);

  const signaturesCount = version?.signatures?.length ?? 0;
  const hasL4Sig = Boolean(version?.signatures?.some((s) => s.role === "staff_l4"));

  const canSignRole = session.role === "workflow_editor" || session.role === "staff_l4";
  const canActivateRole = session.role === "staff_l4";
  const canRollbackRole = session.role === "staff_l4" || session.role === "security_officer";

  const blockingFlags = version?.dryRunReport?.blockingFlags ?? [];
  const hasRedFlag = blockingFlags.length > 0;
  const warningFlags = version?.dryRunReport?.warningFlags ?? [];

  const canApprove =
    version?.status === "AWAITING_SIGNATURES" &&
    canSignRole &&
    !isAuthor &&
    !hasSigned &&
    !hasRedFlag;

  const canActivate =
    version?.status === "AWAITING_SIGNATURES" &&
    canActivateRole &&
    signaturesCount >= 2 &&
    (hasL4Sig || session.role === "staff_l4") &&
    !hasRedFlag;

  const isRollbackEligible =
    version?.status === "SUPERSEDED" || version?.status === "ACTIVE";

  // Actions
  async function handleApprove(decision: "APPROVE" | "REJECT") {
    setActionError(null);
    setActionSuccess(null);

    if (session.role === "staff_l4" && !note.trim()) {
      setActionError("Nhân viên cấp L4 bắt buộc phải nhập ghi chú khi phê duyệt.");
      return;
    }
    if (decision === "REJECT" && !note.trim()) {
      setActionError("Bắt buộc phải nhập lý do khi từ chối.");
      return;
    }

    try {
      setSubmitting(true);
      await approveWorkflowVersion(
        versionId,
        {
          note: note.trim() || undefined,
          decision,
          has_orange_flags: warningFlags.length > 0,
        },
        session.sessionToken,
      );
      setActionSuccess(
        decision === "APPROVE"
          ? "Đã ký duyệt thành công!"
          : "Đã từ chối phiếu đề nghị thay đổi và chuyển phiên bản về bản nháp.",
      );
      setNote("");
      await reload();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Không thể thực hiện phê duyệt.";
      setActionError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleActivate() {
    setActionError(null);
    setActionSuccess(null);
    try {
      setSubmitting(true);
      await activateWorkflowVersion(versionId, session.sessionToken);
      setActionSuccess("Đã kích hoạt phiên bản quy trình. Bản này bắt đầu chạy từ bây giờ.");
      await reload();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Không thể kích hoạt phiên bản.";
      setActionError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRollback() {
    setActionError(null);
    setActionSuccess(null);
    if (!note.trim()) {
      setActionError("Bắt buộc nhập lý do khi khôi phục khẩn cấp.");
      return;
    }

    try {
      setSubmitting(true);
      await rollbackWorkflowVersion(versionId, { note: note.trim() }, session.sessionToken);
      setActionSuccess("Đã khôi phục khẩn cấp về phiên bản này.");
      setNote("");
      await reload();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Không thể khôi phục phiên bản.";
      setActionError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  if (loading && !version) {
    return (
      <div className="page">
        <Skeleton lines={8} />
      </div>
    );
  }

  if (!version) {
    return (
      <div className="page">
        <Alert tone="error">{error || "Không tìm thấy thông tin phiên bản quy trình."}</Alert>
        <AppLink href="/nhan-vien/workflow">
          <Button variant="secondary">Quay lại danh sách</Button>
        </AppLink>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Quy trình duyệt 2 chữ ký • S14</span>
          <h1>Duyệt phiên bản quy trình: {version.versionId}</h1>
          <p>
            Danh mục: <strong>{version.workflowId}</strong> (v{version.version}) • Người soạn:{" "}
            <strong>{version.authoredBy}</strong>
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <AppLink href="/nhan-vien/workflow">
            <Button variant="secondary">Danh sách phiên bản</Button>
          </AppLink>
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            Làm mới
          </Button>
        </div>
      </div>

      {actionError && <Alert tone="error">{actionError}</Alert>}
      {actionSuccess && <Alert tone="success">{actionSuccess}</Alert>}

      <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: "1.5rem" }}>
        {/* CỘT TRÁI: DIFF & METRICS */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
          {/* 1. DIFF RULESET */}
          <Card title="1. Bộ quy tắc xử lý (định nghĩa YAML)">
            <pre
              style={{
                backgroundColor: "#1e293b",
                color: "#e2e8f0",
                padding: "1rem",
                borderRadius: "8px",
                overflowX: "auto",
                fontSize: "0.85rem",
                maxHeight: "300px",
              }}
            >
              {version.sourceYaml || `# Định nghĩa bộ quy tắc cho ${version.versionId}
category: ${version.workflowId}
version: ${version.version}
rules:
  - name: verify_duplicate_window
    condition: time_gap <= duplicate_window_seconds
    action: auto_propose_refund
  - name: velocity_check
    condition: velocity_count >= velocity_threshold
    action: escalate_tier_l4`}
            </pre>
          </Card>

          {/* 2. DRY-RUN METRICS */}
          <Card title="2. Báo cáo kiểm định chạy thử (chạy lại bộ ca mẫu S1-S13)">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "1rem", marginBottom: "1rem" }}>
              <div style={{ padding: "0.75rem", background: "rgba(0,0,0,0.03)", borderRadius: "6px" }}>
                <span className="subtle" style={{ fontSize: "0.8rem", display: "block" }}>Tổng số ca chạy lại</span>
                <strong>{version.dryRunReport?.totalTestCases ?? 13} ca</strong>
              </div>
              <div style={{ padding: "0.75rem", background: "rgba(0,0,0,0.03)", borderRadius: "6px" }}>
                <span className="subtle" style={{ fontSize: "0.8rem", display: "block" }}>Thay đổi quyết định</span>
                <strong>{version.dryRunReport?.changedDecisionsCount ?? 0} ca</strong>
              </div>
              <div style={{ padding: "0.75rem", background: "rgba(0,0,0,0.03)", borderRadius: "6px" }}>
                <span className="subtle" style={{ fontSize: "0.8rem", display: "block" }}>Biến động chi trả</span>
                <strong>{version.dryRunReport?.diffMetrics?.payoutDelta ?? 0} đ</strong>
              </div>
            </div>

            {/* 3. BLOCKING FLAGS */}
            <div>
              <h4 style={{ fontSize: "0.9rem", marginBottom: "0.5rem" }}>3. Cờ cảnh báo vi phạm:</h4>
              {hasRedFlag ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                  {blockingFlags.map((flag) => (
                    <Alert key={flag} tone="error">
                      <strong>CỜ ĐỎ CHẶN:</strong> Phát hiện vi phạm an toàn — {workflowFlagLabel(flag)}. Không thể
                      phê duyệt hoặc kích hoạt phiên bản này!
                    </Alert>
                  ))}
                </div>
              ) : warningFlags.length > 0 ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                  {warningFlags.map((flag) => (
                    <Alert key={flag} tone="warn">
                      <strong>CỜ CAM:</strong> Phát hiện thay đổi — {workflowFlagLabel(flag)}. Bắt buộc phải có chữ ký của nhân viên cấp L4!
                    </Alert>
                  ))}
                </div>
              ) : (
                <p className="subtle" style={{ margin: 0 }}>
                  ✓ Không phát hiện cờ đỏ hoặc vi phạm an toàn. Đạt tiêu chuẩn kích hoạt.
                </p>
              )}
            </div>
          </Card>
        </div>

        {/* CỘT PHẢI: CHỮ KÝ & THAO TÁC DUYỆT */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
          {/* 4. TIẾN ĐỘ CHỮ KÝ */}
          <Card title={`4. Chữ ký phê duyệt (${signaturesCount}/2)`}>
            <div style={{ marginBottom: "1rem" }}>
              <Badge
                tone={
                  version.status === "ACTIVE"
                    ? "success"
                    : version.status === "AWAITING_SIGNATURES"
                    ? "warn"
                    : "neutral"
                }
              >
                {workflowStatusLabel(version.status)}
              </Badge>
            </div>

            {signaturesCount === 0 ? (
              <p className="subtle" style={{ fontSize: "0.85rem" }}>
                Chưa có chữ ký nào. Cần tối thiểu 2 chữ ký độc lập, trong đó ít nhất 1 của nhân viên cấp L4.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", marginBottom: "1rem" }}>
                {version.signatures.map((sig, idx) => (
                  <div
                    key={sig.signatureId || idx}
                    style={{
                      border: "1px solid rgba(0,0,0,0.08)",
                      borderRadius: "6px",
                      padding: "0.75rem",
                      background: "rgba(0,0,0,0.02)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between" }}>
                      <strong>{sig.approverId}</strong>
                      <Badge tone="neutral">{roleLabel(sig.role)}</Badge>
                    </div>
                    {sig.note && (
                      <p style={{ fontSize: "0.85rem", margin: "0.25rem 0 0 0" }}>
                        <em>&quot;{sig.note}&quot;</em>
                      </p>
                    )}
                    <span className="subtle" style={{ fontSize: "0.75rem", display: "block", marginTop: "0.25rem" }}>
                      Ký lúc: {formatDateTime(sig.signedAt)}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {/* LÝ DO KHÔNG THỂ KÝ */}
            {isAuthor && (
              <Alert tone="warn">
                Bạn là người soạn hoặc trình phiên bản này nên không thể tự ký duyệt — nguyên tắc tách bạch trách nhiệm.
              </Alert>
            )}
            {hasSigned && <Alert tone="neutral">Bạn đã ký duyệt phiếu đề nghị thay đổi này.</Alert>}
            {!canSignRole && (
              <Alert tone="neutral">Vai trò của bạn ({roleLabel(session.role)}) không có quyền ký duyệt quy trình.</Alert>
            )}
          </Card>

          {/* 5. KHU VỰC THAO TÁC */}
          <Card title="5. Phê duyệt và kích hoạt">
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div>
                <label
                  htmlFor="approval-note-input"
                  style={{ display: "block", fontSize: "0.85rem", fontWeight: 600, marginBottom: "0.25rem" }}
                >
                  Ghi chú phê duyệt / lý do:
                </label>
                <textarea
                  id="approval-note-input"
                  className="input"
                  rows={3}
                  placeholder="Nhập ghi chú (bắt buộc với nhân viên cấp L4, khi từ chối hoặc khi khôi phục)…"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  style={{ width: "100%", padding: "0.5rem" }}
                  data-testid="approval-note-input"
                />
              </div>

              {/* 6. NÚT APPROVE / REJECT */}
              <div style={{ display: "flex", gap: "0.5rem" }}>
                <Button
                  variant="primary"
                  onClick={() => handleApprove("APPROVE")}
                  disabled={!canApprove || submitting}
                  loading={submitting}
                  data-testid="btn-approve"
                  style={{ flex: 1 }}
                >
                  Ký duyệt
                </Button>
                <Button
                  variant="danger"
                  onClick={() => handleApprove("REJECT")}
                  disabled={version.status !== "AWAITING_SIGNATURES" || !canSignRole || isAuthor || submitting}
                  loading={submitting}
                  data-testid="btn-reject"
                >
                  Từ chối
                </Button>
              </div>

              {/* 7. NÚT ACTIVATE */}
              <div>
                <Button
                  variant="success"
                  onClick={handleActivate}
                  disabled={!canActivate || submitting}
                  loading={submitting}
                  data-testid="btn-activate"
                  style={{ width: "100%" }}
                >
                  Kích hoạt quy trình
                </Button>
                {!canActivateRole && (
                  <span className="subtle" style={{ fontSize: "0.75rem", display: "block", marginTop: "0.25rem" }}>
                    * Chỉ nhân viên cấp L4 mới có quyền kích hoạt sau khi đủ 2 chữ ký.
                  </span>
                )}
                {canActivateRole && signaturesCount < 2 && (
                  <span className="subtle" style={{ fontSize: "0.75rem", display: "block", marginTop: "0.25rem" }}>
                    * Cần tối thiểu 2 chữ ký để có thể kích hoạt (hiện có {signaturesCount}/2).
                  </span>
                )}
              </div>

              {/* 8. NÚT ROLLBACK (BREAK-GLASS) */}
              {canRollbackRole && isRollbackEligible && (
                <div style={{ borderTop: "1px dashed rgba(0,0,0,0.15)", paddingTop: "1rem" }}>
                  <Button
                    variant="danger"
                    onClick={handleRollback}
                    disabled={submitting}
                    loading={submitting}
                    data-testid="btn-rollback"
                    style={{ width: "100%" }}
                  >
                    Khôi phục khẩn cấp về bản này
                  </Button>
                  <span className="subtle" style={{ fontSize: "0.75rem", display: "block", marginTop: "0.25rem" }}>
                    Đưa bản này chạy trở lại và chuyển bản đang lỗi vào lưu trữ.
                  </span>
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

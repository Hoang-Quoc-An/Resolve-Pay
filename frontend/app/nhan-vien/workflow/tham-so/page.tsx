"use client";

import { useCallback, useState } from "react";
import { AppLink } from "../../../components/AppLink";
import { StaffShell } from "../../../components/StaffShell";
import { Alert, Badge, Button, Card, Skeleton } from "../../../components/ui";
import { createWorkflowParamVersion, getWorkflowParams } from "../../../../lib/api";
import { workflowStatusLabel } from "../../../../lib/format";
import { useAsyncData } from "../../../../lib/hooks";
import type { StaffSession, WorkflowParamVersion } from "../../../../types";

export default function WorkflowParamsPage() {
  return (
    <StaffShell>
      {(session) => <WorkflowParamsView session={session} />}
    </StaffShell>
  );
}

export function WorkflowParamsView({ session }: { session: StaffSession }) {
  const loadParams = useCallback(async (): Promise<WorkflowParamVersion> => {
    return getWorkflowParams(session.sessionToken);
  }, [session.sessionToken]);

  const { data: activeParam, loading, reload } = useAsyncData(loadParams);

  // Form State
  const [l1Max, setL1Max] = useState<number>(200000);
  const [l2Max, setL2Max] = useState<number>(500000);
  const [l3Max, setL3Max] = useState<number>(5000000);

  const [slaL1, setSlaL1] = useState<number>(2);
  const [slaL2, setSlaL2] = useState<number>(4);
  const [slaL3, setSlaL3] = useState<number>(8);
  const [slaL4, setSlaL4] = useState<number>(16);

  const [duplicateWindow, setDuplicateWindow] = useState<number>(600);
  const [velocityThreshold, setVelocityThreshold] = useState<number>(3);
  const [velocityLookbackDays, setVelocityLookbackDays] = useState<number>(30);

  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Client-side validation function
  function validateParams(): string | null {
    if (l1Max <= 0 || l2Max <= 0 || l3Max <= 0) {
      return "Hạn mức tối đa của các cấp L1, L2, L3 phải lớn hơn 0.";
    }
    if (!(l1Max < l2Max && l2Max < l3Max)) {
      return "Hạn mức các cấp phải tăng đơn điệu nghiêm ngặt: L1 < L2 < L3 (không được có khoảng hở hoặc chồng lấn).";
    }
    if (slaL1 <= 0 || slaL2 <= 0 || slaL3 <= 0 || slaL4 <= 0) {
      return "Hạn xử lý cam kết phải là số nguyên dương lớn hơn 0.";
    }
    if (duplicateWindow <= 0) {
      return "Cửa sổ phát hiện giao dịch trùng lặp phải lớn hơn 0 giây.";
    }
    if (velocityThreshold < 1) {
      return "Ngưỡng tần suất giao dịch phải lớn hơn hoặc bằng 1.";
    }
    if (velocityLookbackDays < 1) {
      return "Số ngày quét tần suất phải lớn hơn hoặc bằng 1.";
    }
    return null;
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    setFormSuccess(null);

    const validationMsg = validateParams();
    if (validationMsg) {
      setFormError(validationMsg);
      return;
    }

    try {
      setSubmitting(true);
      const payload = {
        tier_limits: {
          L1: { max_amount: l1Max, requires_risk_score: ["low"] },
          L2: { max_amount: l2Max },
          L3: { max_amount: l3Max, note_required: true },
          L4: { max_amount: null, dual_approval: true, note_required: true },
        },
        approval_sla_business_hours: {
          L1: slaL1,
          L2: slaL2,
          L3: slaL3,
          L4: slaL4,
        },
        duplicate_window_seconds: duplicateWindow,
        velocity_threshold: velocityThreshold,
        velocity_lookback_days: velocityLookbackDays,
      };

      const result = await createWorkflowParamVersion({ params: payload }, session.sessionToken);
      setFormSuccess(
        `Đã tạo thành công phiên bản tham số mới (mã ${result.paramVersionId}, trạng thái ${workflowStatusLabel(result.status)}). Bản này được lưu dưới dạng bản nháp và cần qua quy trình duyệt để kích hoạt.`,
      );
      await reload();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Không thể tạo bản ghi tham số.";
      setFormError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Quản trị Tham số L3 • S15</span>
          <h1>Cấu hình tham số vận hành quy trình</h1>
          <p>
            Chỉnh sửa hạn mức phê duyệt L1–L4, hạn xử lý cam kết, cửa sổ phát hiện giao dịch trùng,
            và ngưỡng rủi ro tần suất. Bản cập nhật được tạo dưới dạng <strong>bản nháp</strong> và cần qua quy trình 2 chữ ký.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <AppLink href="/nhan-vien/workflow">
            <Button variant="secondary">Danh sách quy trình</Button>
          </AppLink>
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            Làm mới
          </Button>
        </div>
      </div>

      {formError && <Alert tone="error">{formError}</Alert>}
      {formSuccess && <Alert tone="success">{formSuccess}</Alert>}

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1.5rem" }}>
        {/* CỘT TRÁI: FORM CHỈNH SỬA */}
        <Card title="Tạo đề xuất thay đổi tham số (bản nháp)">
          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
            {/* NHÓM 1: HẠN MỨC */}
            <div>
              <h4 style={{ fontSize: "0.95rem", marginBottom: "0.75rem" }}>1. Hạn mức phê duyệt (VNĐ)</h4>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <div>
                  <label htmlFor="input-l1-max" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                    Hạn mức tối đa L1:
                  </label>
                  <input
                    id="input-l1-max"
                    type="number"
                    className="input"
                    value={l1Max}
                    onChange={(e) => setL1Max(Number(e.target.value))}
                    data-testid="input-l1-max"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-l2-max" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                    Hạn mức tối đa L2:
                  </label>
                  <input
                    id="input-l2-max"
                    type="number"
                    className="input"
                    value={l2Max}
                    onChange={(e) => setL2Max(Number(e.target.value))}
                    data-testid="input-l2-max"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-l3-max" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                    Hạn mức tối đa L3:
                  </label>
                  <input
                    id="input-l3-max"
                    type="number"
                    className="input"
                    value={l3Max}
                    onChange={(e) => setL3Max(Number(e.target.value))}
                    data-testid="input-l3-max"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-l4-max" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                    Hạn mức L4 (bất biến):
                  </label>
                  <input
                    id="input-l4-max"
                    type="text"
                    className="input"
                    disabled
                    value="Không giới hạn — bắt buộc duyệt kép"
                    style={{ width: "100%", padding: "0.5rem", background: "rgba(0,0,0,0.05)" }}
                  />
                </div>
              </div>
            </div>

            {/* NHÓM 2: SLA */}
            <div>
              <h4 style={{ fontSize: "0.95rem", marginBottom: "0.75rem" }}>2. Hạn xử lý cam kết (giờ làm việc)</h4>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label htmlFor="input-sla-l1" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>Hạn xử lý cấp L1 (giờ):</label>
                  <input
                    id="input-sla-l1"
                    type="number"
                    className="input"
                    value={slaL1}
                    onChange={(e) => setSlaL1(Number(e.target.value))}
                    data-testid="input-sla-l1"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-sla-l2" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>Hạn xử lý cấp L2 (giờ):</label>
                  <input
                    id="input-sla-l2"
                    type="number"
                    className="input"
                    value={slaL2}
                    onChange={(e) => setSlaL2(Number(e.target.value))}
                    data-testid="input-sla-l2"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-sla-l3" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>Hạn xử lý cấp L3 (giờ):</label>
                  <input
                    id="input-sla-l3"
                    type="number"
                    className="input"
                    value={slaL3}
                    onChange={(e) => setSlaL3(Number(e.target.value))}
                    data-testid="input-sla-l3"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div>
                  <label htmlFor="input-sla-l4" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>Hạn xử lý cấp L4 (giờ):</label>
                  <input
                    id="input-sla-l4"
                    type="number"
                    className="input"
                    value={slaL4}
                    onChange={(e) => setSlaL4(Number(e.target.value))}
                    data-testid="input-sla-l4"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
              </div>
            </div>

            {/* NHÓM 3: GIAO DỊCH TRÙNG & TẦN SUẤT */}
            <div>
              <h4 style={{ fontSize: "0.95rem", marginBottom: "0.75rem" }}>3. Giao dịch trùng và tần suất</h4>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <div>
                  <label htmlFor="input-dup-window" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                    Cửa sổ phát hiện trùng lặp (giây):
                  </label>
                  <input
                    id="input-dup-window"
                    type="number"
                    className="input"
                    value={duplicateWindow}
                    onChange={(e) => setDuplicateWindow(Number(e.target.value))}
                    data-testid="input-dup-window"
                    style={{ width: "100%", padding: "0.5rem" }}
                  />
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                  <div>
                    <label htmlFor="input-velocity-threshold" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                      Ngưỡng tần suất (lần):
                    </label>
                    <input
                      id="input-velocity-threshold"
                      type="number"
                      className="input"
                      value={velocityThreshold}
                      onChange={(e) => setVelocityThreshold(Number(e.target.value))}
                      data-testid="input-velocity-threshold"
                      style={{ width: "100%", padding: "0.5rem" }}
                    />
                  </div>
                  <div>
                    <label htmlFor="input-velocity-lookback" style={{ display: "block", fontSize: "0.85rem", fontWeight: 600 }}>
                      Quét trong (ngày):
                    </label>
                    <input
                      id="input-velocity-lookback"
                      type="number"
                      className="input"
                      value={velocityLookbackDays}
                      onChange={(e) => setVelocityLookbackDays(Number(e.target.value))}
                      data-testid="input-velocity-lookback"
                      style={{ width: "100%", padding: "0.5rem" }}
                    />
                  </div>
                </div>
              </div>
            </div>

            <Button
              variant="primary"
              type="submit"
              loading={submitting}
              data-testid="btn-submit-params"
              style={{ width: "100%", marginTop: "0.5rem" }}
            >
              Tạo bản nháp tham số
            </Button>
          </form>
        </Card>

        {/* CỘT PHẢI: THAM SỐ ACTIVE HIỆN TẠI */}
        <Card title="Tham số đang áp dụng">
          {loading && !activeParam ? (
            <Skeleton lines={6} />
          ) : activeParam ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div>
                <span className="subtle" style={{ fontSize: "0.85rem", display: "block" }}>
                  Mã phiên bản:
                </span>
                <strong>{activeParam.paramVersionId}</strong>
                <span style={{ marginLeft: "0.5rem" }}>
                  <Badge tone="success">{workflowStatusLabel(activeParam.status)}</Badge>
                </span>
              </div>

              <div>
                <h4 style={{ fontSize: "0.9rem", marginBottom: "0.5rem" }}>Hạn mức hiện hành:</h4>
                <ul style={{ paddingLeft: "1.25rem", margin: 0, fontSize: "0.85rem" }}>
                  <li>L1: ≤ {activeParam.params?.tier_limits?.L1?.max_amount?.toLocaleString("vi-VN")} đ</li>
                  <li>L2: ≤ {activeParam.params?.tier_limits?.L2?.max_amount?.toLocaleString("vi-VN")} đ</li>
                  <li>L3: ≤ {activeParam.params?.tier_limits?.L3?.max_amount?.toLocaleString("vi-VN")} đ</li>
                  <li>L4: &gt; {activeParam.params?.tier_limits?.L3?.max_amount?.toLocaleString("vi-VN")} đ (duyệt kép)</li>
                </ul>
              </div>

              <div>
                <h4 style={{ fontSize: "0.9rem", marginBottom: "0.5rem" }}>Hạn xử lý hiện hành:</h4>
                <ul style={{ paddingLeft: "1.25rem", margin: 0, fontSize: "0.85rem" }}>
                  <li>L1: {activeParam.params?.approval_sla_business_hours?.L1}h</li>
                  <li>L2: {activeParam.params?.approval_sla_business_hours?.L2}h</li>
                  <li>L3: {activeParam.params?.approval_sla_business_hours?.L3}h</li>
                  <li>L4: {activeParam.params?.approval_sla_business_hours?.L4}h</li>
                </ul>
              </div>

              <div>
                <h4 style={{ fontSize: "0.9rem", marginBottom: "0.5rem" }}>Quy tắc chống gian lận:</h4>
                <ul style={{ paddingLeft: "1.25rem", margin: 0, fontSize: "0.85rem" }}>
                  <li>Cửa sổ trùng lặp: {activeParam.params?.duplicate_window_seconds}s</li>
                  <li>
                    Ngưỡng tần suất: {activeParam.params?.velocity_threshold} khiếu nại trong{" "}
                    {activeParam.params?.velocity_lookback_days} ngày
                  </li>
                </ul>
              </div>
            </div>
          ) : (
            <p className="subtle">Chưa có thông tin tham số đang áp dụng.</p>
          )}
        </Card>
      </div>
    </div>
  );
}

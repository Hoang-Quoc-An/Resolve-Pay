"use client";

import { useEffect, useState } from "react";
import { ApiError, fetchWorkflowVersions, runDryRunInvestigation } from "../../../lib/api";
import {
  CLASSIFICATION_LABEL,
  formatMoney,
  formatTime,
  staffStateLabel,
  TOOL_LABEL,
  workflowStatusLabel,
} from "../../../lib/format";
import type { ComplaintCategory, DryRunResult, WorkflowVersionSummary } from "../../../types";
import { Alert, Badge, Button, EmptyState, Field } from "../../components/ui";

const CATEGORIES: Array<{ value: ComplaintCategory; label: string }> = [
  { value: "tru_tien_hai_lan", label: "Trừ tiền hai lần" },
  { value: "chuyen_nham", label: "Chuyển nhầm" },
  { value: "tien_chua_ve", label: "Tiền chưa về" },
  { value: "hoan_tien", label: "Hoàn tiền" },
];

export function DryRunPanel() {
  const [txId, setTxId] = useState("GD-3003");
  const [category, setCategory] = useState<ComplaintCategory>("tru_tien_hai_lan");
  const [userId, setUserId] = useState("cus_882");
  const [workflowVersionId, setWorkflowVersionId] = useState("");
  const [workflowVersions, setWorkflowVersions] = useState<WorkflowVersionSummary[]>([]);
  const [result, setResult] = useState<DryRunResult | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  // Danh sách version chỉ để điền ô chọn. Không lấy được thì ô chọn rỗng và
  // lần chạy rơi về bản ACTIVE — màn hình vẫn dùng được.
  useEffect(() => {
    let cancelled = false;
    fetchWorkflowVersions()
      .then((versions) => {
        if (!cancelled) setWorkflowVersions(versions);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  async function investigate(event: React.FormEvent) {
    event.preventDefault();
    setRunning(true);
    setError("");
    setResult(null);
    try {
      setResult(
        await runDryRunInvestigation({
          txId,
          category,
          authenticatedUserId: userId,
          workflowVersionId: workflowVersionId || null,
        }),
      );
    } catch (err) {
      // Backend trả 404 khi cờ ENABLE_DEBUG_INVESTIGATE đang tắt — nói rõ nguyên
      // nhân thay vì để người dùng tưởng giao dịch không tồn tại.
      setError(
        err instanceof ApiError && err.status === 404
          ? "Máy chủ đang tắt cờ ENABLE_DEBUG_INVESTIGATE. Bật cờ rồi khởi động lại máy chủ để dùng màn này."
          : err instanceof Error
            ? err.message
            : "Không chạy được điều tra.",
      );
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="dry-run-layout">
      <form className="dry-run-form" onSubmit={investigate}>
        <h2>Tham số đầu vào</h2>
        <p>
          Hệ điều tra chạy trên dữ liệu thật và vẫn kiểm tra quyền sở hữu giao dịch ở mọi công cụ. Lần
          chạy này <strong>không tạo yêu cầu</strong> và không sinh đề xuất hoàn tiền.
        </p>

        <Field label="Mã giao dịch" required>
          <input value={txId} onChange={(event) => setTxId(event.target.value)} autoComplete="off" />
        </Field>

        <Field label="Loại khiếu nại" required>
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value as ComplaintCategory)}
          >
            {CATEGORIES.map((item) => (
              <option value={item.value} key={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </Field>

        <Field
          label="Khách hàng đã xác thực"
          required
          hint="Hệ thống sẽ chặn nếu giao dịch không thuộc về khách hàng này."
        >
          <input value={userId} onChange={(event) => setUserId(event.target.value)} autoComplete="off" />
        </Field>

        <Field
          label="Bản quy trình"
          hint="Chạy thử trên một bản quy tắc cụ thể mà không đụng yêu cầu thật. Bỏ trống là dùng bản đang chạy."
        >
          <select
            value={workflowVersionId}
            onChange={(event) => setWorkflowVersionId(event.target.value)}
          >
            <option value="">Bản đang chạy</option>
            {workflowVersions.map((version) => (
              <option value={version.versionId} key={version.versionId}>
                {version.semver} · {workflowStatusLabel(version.status)} · {version.ruleCount} quy tắc
              </option>
            ))}
          </select>
        </Field>

        {error ? <Alert>{error}</Alert> : null}

        <Button type="submit" loading={running}>
          Chạy điều tra
        </Button>
      </form>

      <section className="dry-run-result" aria-live="polite">
        <div className="dry-run-result-heading">
          <h2>Kết quả kiểm chứng được</h2>
          {result ? (
            <Badge tone="success">{staffStateLabel(result.state)}</Badge>
          ) : (
            <Badge>Chưa chạy</Badge>
          )}
        </div>

        {!result ? (
          <EmptyState
            title="Dòng thời gian từng công cụ sẽ hiện ở đây"
            description="Gợi ý kịch bản trùng lặp: GD-3003 · trừ tiền hai lần · cus_882."
          />
        ) : (
          <>
            <div className="result-facts">
              <div>
                <span>Phân loại</span>
                <strong>
                  {result.classification
                    ? (CLASSIFICATION_LABEL[result.classification] ?? result.classification)
                    : "—"}
                </strong>
              </div>
              <div>
                <span>Căn cứ chính sách</span>
                <strong>{result.clauseCode ?? "—"}</strong>
              </div>
              <div>
                <span>Số công cụ đã gọi</span>
                <strong>{result.toolCalls.length}</strong>
              </div>
              <div>
                <span>Quy tắc đã khớp</span>
                <strong>
                  {result.ruleId ?? "—"}
                  {result.workflowSemver ? ` · ${result.workflowSemver}` : ""}
                </strong>
              </div>
            </div>

            {result.details ? (
              <div className="result-facts">
                <div>
                  <span>Giao dịch khớp</span>
                  <strong>{result.details.matchedTxId ?? "Không có"}</strong>
                </div>
                <div>
                  <span>Khoảng cách</span>
                  <strong>
                    {result.details.timeGapSeconds !== null
                      ? `${result.details.timeGapSeconds} giây`
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span>Số tiền trùng</span>
                  <strong>
                    {result.details.duplicateAmount !== null
                      ? formatMoney(result.details.duplicateAmount)
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span>Nguồn đối chiếu</span>
                  <strong>{result.details.source ?? "—"}</strong>
                </div>
              </div>
            ) : null}

            {result.evidence.length ? (
              <ul className="evidence-list">
                {result.evidence.map((item, index) => (
                  <li key={item}>
                    <span>Bằng chứng #{index + 1}</span>
                    <strong>{item}</strong>
                  </li>
                ))}
              </ul>
            ) : null}

            <h3>Các công cụ đã gọi</h3>
            <ol className="tool-timeline">
              {result.toolCalls.map((call, index) => (
                <li key={`${call.timestamp}-${call.toolName}-${index}`}>
                  <span aria-hidden="true">{index + 1}</span>
                  <div>
                    <strong>{TOOL_LABEL[call.toolName] ?? call.toolName}</strong>
                    <time>{formatTime(call.timestamp)}</time>
                    <code>{call.outputSummary}</code>
                  </div>
                </li>
              ))}
              {!result.toolCalls.length ? (
                <li className="muted-note">Hệ điều tra kết luận mà không cần gọi công cụ nào.</li>
              ) : null}
            </ol>
          </>
        )}
      </section>
    </div>
  );
}

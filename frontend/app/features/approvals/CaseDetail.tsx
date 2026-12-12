"use client";

import { useMemo, useState } from "react";
import {
  CATEGORY_LABEL,
  CLASSIFICATION_LABEL,
  decisionLabel,
  describeAction,
  formatCountdown,
  formatDateTime,
  formatMoney,
  fraudFlagLabel,
  OPTION_LABEL,
  PROPOSAL_STATUS_LABEL,
  RISK_LABEL,
} from "../../../lib/format";
import type { CaseDetail as CaseDetailData, RiskFactor, StaffSession } from "../../../types";
import { Alert, Badge, Button, Field } from "../../components/ui";

export type Decision = "approve" | "reject" | "more" | "modify";

const TIER_LEVEL: Record<string, number> = { L1: 1, L2: 2, L3: 3, L4: 4 };

const DECISION_COPY: Record<Decision, { title: string; body: string; confirm: string }> = {
  approve: {
    title: "Xác nhận phê duyệt hoàn tiền?",
    body: "Hệ thống sẽ tái kiểm tra trạng thái giao dịch trước khi chuyển tiền. Quyết định và danh tính của bạn được ghi vĩnh viễn vào nhật ký truy vết.",
    confirm: "Phê duyệt",
  },
  reject: {
    title: "Xác nhận từ chối hồ sơ?",
    body: "Khách hàng sẽ thấy yêu cầu không được chấp thuận kèm lý do bạn nhập, và có quyền đề nghị xem xét lại một lần.",
    confirm: "Từ chối",
  },
  more: {
    title: "Yêu cầu điều tra bổ sung?",
    body: "Hồ sơ quay lại chặng điều tra để thu thập thêm bằng chứng. Đề xuất hiện tại tạm dừng chờ kết quả mới.",
    confirm: "Gửi yêu cầu",
  },
  modify: {
    title: "Điều chỉnh số tiền đề xuất?",
    body: "Số tiền mới sẽ được định tuyến lại theo hạn mức. Nếu vượt thẩm quyền của bạn, hồ sơ chuyển lên cấp cao hơn thay vì được duyệt ngay.",
    confirm: "Lưu điều chỉnh",
  },
};

function riskTone(level: RiskFactor["level"]) {
  return level === "high" ? "danger" : level === "medium" ? "warning" : "success";
}

export function CaseDetail({
  detail,
  session,
  loading = false,
  onBack,
  onDecision,
}: {
  detail: CaseDetailData;
  session: StaffSession;
  loading?: boolean;
  onBack: () => void;
  onDecision: (decision: Decision, payload: { note: string; newAmount?: number }) => Promise<void>;
}) {
  const { proposal, ticket, policy, riskFactors, approvalChain, timeline } = detail;

  const [note, setNote] = useState("");
  const [newAmount, setNewAmount] = useState(String(proposal.amount));
  const [modal, setModal] = useState<Decision | null>(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const beyondAuthority = session.roleLevel < (TIER_LEVEL[proposal.recommendedTier] ?? 4);
  const resolved = !["AWAITING_APPROVAL", "AWAITING_SECOND_APPROVAL"].includes(proposal.status);
  const locked = beyondAuthority || resolved || loading;

  const sla = useMemo(() => formatCountdown(proposal.slaDeadline), [proposal.slaDeadline]);
  const amountNumber = Number(newAmount.replace(/\D/g, ""));
  const amountChanged = amountNumber > 0 && amountNumber !== proposal.amount;

  function ask(decision: Decision) {
    setError("");
    if (!note.trim()) {
      setError("Ghi chú là bắt buộc: đây là căn cứ giải trình cho quyết định của bạn.");
      return;
    }
    if (decision === "modify" && !amountChanged) {
      setError("Nhập số tiền khác với đề xuất hiện tại trước khi điều chỉnh.");
      return;
    }
    setModal(decision);
  }

  async function confirm() {
    if (!modal) return;
    setSubmitting(true);
    try {
      await onDecision(modal, {
        note,
        newAmount: modal === "modify" ? amountNumber : undefined,
      });
      setModal(null);
      setNote("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thực hiện được thao tác.");
      setModal(null);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page case-page">
      <div className="case-topline">
        <button type="button" className="back-link" onClick={onBack}>
          ← Hàng chờ phê duyệt
        </button>
        <span className={sla.overdue ? "sla-overdue" : sla.urgent ? "sla-urgent" : undefined}>
          Hạn xử lý: <strong>{sla.label}</strong>
          {proposal.slaDeadline ? <small> · {formatDateTime(proposal.slaDeadline)}</small> : null}
        </span>
      </div>

      <div className="page-heading">
        <div>
          <span className="eyebrow">Hồ sơ quyết định</span>
          <h1>{proposal.proposalId}</h1>
          <p>
            Yêu cầu {ticket.ticketId} · khách hàng {ticket.customerId ?? "—"} ·{" "}
            {ticket.category ? (CATEGORY_LABEL[ticket.category] ?? ticket.category) : "—"}
          </p>
        </div>
        <Badge
          tone={
            proposal.status === "EXECUTED" || proposal.status === "APPROVED"
              ? "success"
              : proposal.status === "REJECTED" || proposal.status === "EXECUTION_FAILED"
                ? "danger"
                : "info"
          }
        >
          {PROPOSAL_STATUS_LABEL[proposal.status]}
        </Badge>
      </div>

      {beyondAuthority ? (
        <div className="authority-banner" role="status">
          <span className="authority-icon" aria-hidden="true">
            !
          </span>
          <div>
            <strong>Hồ sơ vượt thẩm quyền phê duyệt của bạn</strong>
            <p>
              Bạn đang ở cấp {session.tier}. Hồ sơ {formatMoney(proposal.amount)} yêu cầu cấp{" "}
              {proposal.recommendedTier}. Hồ sơ vẫn nằm trong hàng chờ của cấp{" "}
              {proposal.recommendedTier} và không cần bạn chuyển tiếp.
            </p>
            <small>Bạn có thể xem toàn bộ hồ sơ để nắm tình huống, nhưng không thao tác được.</small>
          </div>
        </div>
      ) : null}

      {resolved && !beyondAuthority ? (
        <Alert tone="info" title="Hồ sơ đã có quyết định">
          Trạng thái hiện tại là “{PROPOSAL_STATUS_LABEL[proposal.status]}”. Không thể thao tác thêm
          trên hồ sơ này.
        </Alert>
      ) : null}

      <Alert tone="info" title="🤖 TÓM TẮT TỰ ĐỘNG BỞI AI — TIỆN ÍCH ĐỌC NHANH (ADR-009)">
        <ul className="ai-summary-list">
          <li>
            <strong>Sự cố ghi nhận:</strong> Khiếu nại {ticket.category ? (CATEGORY_LABEL[ticket.category] ?? ticket.category) : "giao dịch"} (Mã: {ticket.ticketId}).
          </li>
          <li>
            <strong>Kết luận điều tra:</strong> Hệ thống xác nhận phương án {OPTION_LABEL[proposal.option] ?? proposal.option}.
          </li>
          <li>
            <strong>Đánh giá rủi ro:</strong> Cờ gian lận = {fraudFlagLabel(proposal.fraudFlag).toUpperCase()}, Rủi ro = {RISK_LABEL[proposal.riskScore].toUpperCase()}.
          </li>
          <li>
            <strong>Phương án & Căn cứ:</strong> Đủ điều kiện hoàn {formatMoney(proposal.amount)} theo Căn cứ quy định{" "}
            <strong>
              {policy.sourceRef ?? "điều khoản chính sách đã đối chiếu"}
            </strong>.
          </li>
        </ul>

        <div className="ai-policy-excerpt">
          <strong>📖 Đoạn văn bản chính sách RAG trích xuất làm Căn cứ:</strong>
          <p>
            &ldquo;{policy.citationInternal ?? policy.citationCustomer ?? "Không có trích dẫn văn bản"}&rdquo;
          </p>
          <span>
            Nguồn trích dẫn: {policy.sourceRef ?? "Quy trình SOP ResolvePay"}. Mã điều khoản được hiển thị ở mục Căn cứ chính sách bên dưới.
          </span>
        </div>

        <small className="ai-summary-note">
          * Bản tóm tắt AI chỉ là tiện ích đọc nhanh. Vui lòng đối chiếu với dữ liệu nhật ký thô (Transcript) ngay bên dưới trước khi bấm duyệt.
        </small>
      </Alert>

      <div className="case-layout">
        <div className="decision-column">
          <section className="decision-card conclusion-card">
            <span className="decision-index" aria-hidden="true">
              01
            </span>
            <div>
              <h2>Kết luận điều tra</h2>
              <p className="decision-lead">
                {ticket.classification
                  ? (CLASSIFICATION_LABEL[ticket.classification] ?? ticket.classification)
                  : "Hệ điều tra chưa đưa ra phân loại"}
              </p>
              <div className="inline-facts">
                <span>
                  Phương án đề xuất:{" "}
                  <strong>{OPTION_LABEL[proposal.option] ?? proposal.option}</strong>
                </span>
                <span>
                  Rủi ro: <strong>{RISK_LABEL[proposal.riskScore]}</strong>
                </span>
                <span>
                  Cờ gian lận: <strong>{fraudFlagLabel(proposal.fraudFlag)}</strong>
                </span>
              </div>
              {ticket.note ? <blockquote className="customer-note">“{ticket.note}”</blockquote> : null}
            </div>
          </section>

          <div className="decision-pair">
            <section className="decision-card">
              <span className="decision-index" aria-hidden="true">
                02
              </span>
              <div>
                <h2>Bằng chứng hệ thống</h2>
                {proposal.evidence.length ? (
                  <ul className="evidence-list">
                    {proposal.evidence.map((item, index) => (
                      <li key={item}>
                        <span>Bằng chứng #{index + 1}</span>
                        <strong>{item}</strong>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="muted-note">
                    Hệ điều tra không ghi nhận bằng chứng đối chiếu nào cho hồ sơ này.
                  </p>
                )}
              </div>
            </section>

            <section className="decision-card">
              <span className="decision-index" aria-hidden="true">
                03
              </span>
              <div>
                <h2>Căn cứ chính sách</h2>
                {policy.clauseCode ? (
                  <>
                    <code>{policy.clauseCode}</code>
                    <p>{policy.citationInternal ?? "Không tra được nội dung điều khoản."}</p>
                    {policy.citationCustomer ? (
                      <details>
                        <summary>Câu chữ gửi khách hàng</summary>
                        <p>{policy.citationCustomer}</p>
                      </details>
                    ) : null}
                  </>
                ) : (
                  <p className="muted-note">Hồ sơ chưa gắn mã điều khoản chính sách.</p>
                )}
              </div>
            </section>
          </div>

          <section className="decision-card counter-card">
            <span className="decision-index" aria-hidden="true">
              04
            </span>
            <div>
              <h2>Phản chứng và rủi ro cần cân nhắc</h2>
              <ul className="risk-list">
                {riskFactors.map((factor) => (
                  <li key={factor.label}>
                    <Badge tone={riskTone(factor.level)}>{factor.label}</Badge>
                    <p>{factor.detail}</p>
                  </li>
                ))}
              </ul>
            </div>
          </section>

          <section className="proposal-card">
            <div>
              <span>Đề xuất từ hệ thống</span>
              <h2>{OPTION_LABEL[proposal.option] ?? proposal.option}</h2>
              <strong>{formatMoney(proposal.amount)}</strong>
            </div>
            <div className="proposal-meta">
              <span>
                Cấp duyệt yêu cầu <b>{proposal.recommendedTier}</b>
              </span>
              <span>
                Phê duyệt của người <b>bắt buộc</b>
              </span>
              {proposal.supersededProposalId ? (
                <span>
                  Thay thế <b>{proposal.supersededProposalId}</b>
                </span>
              ) : null}
            </div>
          </section>

          <section className="review-card" aria-label="Căn cứ chọn cấp duyệt">
            <h2>Vì sao hồ sơ cần {proposal.recommendedTier} duyệt?</h2>
            {detail.routingHistory?.length ? (
              <ol>
                {detail.routingHistory.map((event) => (
                  <li key={event.id}>
                    <strong>{{ initial: "Xếp cấp ban đầu", amount_changed: "Điều chỉnh số tiền",
                      sla: "Chuyển cấp do quá hạn", appeal: "Khiếu nại lại" }[event.kind]} · {event.tier}</strong>
                    {event.reasons.map((reason) => <p key={reason}>{reason}</p>)}
                  </li>
                ))}
              </ol>
            ) : (
              <p>Hồ sơ chưa có bản ghi giải thích cấp duyệt.</p>
            )}
          </section>

          <section className="review-card">
            <h2>Quyết định của bạn</h2>
            <Field
              label="Ghi chú người duyệt"
              required
              hint="Ghi rõ căn cứ. Nội dung này được lưu vào nhật ký truy vết cùng danh tính của bạn."
            >
              <textarea
                rows={4}
                value={note}
                onChange={(event) => setNote(event.target.value)}
                disabled={locked}
                placeholder="Ví dụ: đã đối chiếu hai giao dịch cùng mã tham chiếu, xác nhận trùng lặp kỹ thuật."
              />
            </Field>

            <details className="modify-amount">
              <summary>Điều chỉnh số tiền hoàn</summary>
              <Field label="Số tiền mới" hint="Số tiền mới sẽ được định tuyến lại theo hạn mức phê duyệt.">
                <input
                  inputMode="numeric"
                  value={newAmount}
                  onChange={(event) => setNewAmount(event.target.value)}
                  disabled={locked}
                />
              </Field>
              <Button variant="secondary" onClick={() => ask("modify")} disabled={locked}>
                Lưu số tiền điều chỉnh
              </Button>
            </details>

            {error ? <Alert>{error}</Alert> : null}

            <div className="decision-actions">
              <Button onClick={() => ask("approve")} disabled={locked}>
                Phê duyệt
              </Button>
              <Button variant="danger" onClick={() => ask("reject")} disabled={locked}>
                Từ chối
              </Button>
              <Button variant="secondary" onClick={() => ask("more")} disabled={locked}>
                Yêu cầu bổ sung
              </Button>
            </div>
          </section>
        </div>

        <aside className="timeline-card">
          <h2>Lịch sử hồ sơ</h2>

          {approvalChain.length ? (
            <ol className="approval-chain">
              {approvalChain.map((entry) => (
                <li key={entry.approvalId}>
                  <time>{formatDateTime(entry.decidedAt)}</time>
                  <strong>
                    {decisionLabel(entry.decision)} · cấp {entry.tier}
                  </strong>
                  <p>
                    {entry.approverId}
                    {entry.note ? ` — ${entry.note}` : ""}
                  </p>
                  {entry.amountAfter !== null && entry.amountBefore !== null ? (
                    <small>
                      {formatMoney(entry.amountBefore)} → {formatMoney(entry.amountAfter)}
                    </small>
                  ) : null}
                </li>
              ))}
            </ol>
          ) : (
            <p className="muted-note">Chưa có lượt phê duyệt nào trên hồ sơ này.</p>
          )}

          <h3>Vết xử lý</h3>
          <ol className="timeline-list">
            {timeline
              .slice()
              .reverse()
              .map((event) => (
                <li key={event.logId}>
                  <time>{formatDateTime(event.timestamp)}</time>
                  <strong>{describeAction(event.action)}</strong>
                  <p>{event.outputSummary}</p>
                  <small>{event.actor}</small>
                </li>
              ))}
            {!timeline.length ? <li className="muted-note">Chưa có sự kiện nào được ghi.</li> : null}
          </ol>
          <p className="timeline-note">
            Mọi bước đều được ghi thêm mà không sửa, không xóa, đủ để dựng lại toàn bộ quyết định khi cần giải trình.
          </p>
        </aside>
      </div>

      {modal ? (
        <div className="modal-backdrop" role="presentation">
          <section className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
            <span className={`modal-mark modal-${modal}`} aria-hidden="true">
              {modal === "approve" ? "✓" : modal === "reject" ? "×" : "→"}
            </span>
            <h2 id="modal-title">{DECISION_COPY[modal].title}</h2>
            <p>{DECISION_COPY[modal].body}</p>
            {modal === "modify" ? (
              <p className="modal-amount">
                {formatMoney(proposal.amount)} → <strong>{formatMoney(amountNumber)}</strong>
              </p>
            ) : null}
            <blockquote>“{note}”</blockquote>
            <div className="modal-actions">
              <Button variant="ghost" onClick={() => setModal(null)} disabled={submitting}>
                Quay lại
              </Button>
              <Button
                variant={modal === "reject" ? "danger" : "primary"}
                onClick={confirm}
                loading={submitting}
              >
                {DECISION_COPY[modal].confirm}
              </Button>
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}

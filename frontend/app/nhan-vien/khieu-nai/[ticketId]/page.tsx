"use client";

import { AppLink } from "../../../components/AppLink";
import { useParams, useRouter } from "next/navigation";
import { useCallback } from "react";
import {
  getConversationSummary,
  getStaffComplaints,
  getTicketConversation,
  reviewManualComplaint,
} from "../../../../lib/api";
import {
  CATEGORY_LABEL,
  CLASSIFICATION_LABEL,
  formatCountdown,
  formatDateTime,
  formatMoney,
  REASON_LABEL,
  staffStateLabel,
  stateTone,
} from "../../../../lib/format";
import { useAsyncData } from "../../../../lib/hooks";
import type { ComplaintCategory, ManualReviewAction, StaffSession } from "../../../../types";
import { StaffShell } from "../../../components/StaffShell";
import { useToast } from "../../../components/Toast";
import { Alert, Badge, Button, Skeleton } from "../../../components/ui";
import { ConversationEvidence } from "../../../features/complaints/ConversationEvidence";
import { ManualReviewPanel } from "../../../features/complaints/ManualReviewPanel";

function TicketView({ session, ticketId }: { session: StaffSession; ticketId: string }) {
  const router = useRouter();
  const toast = useToast();

  // Danh sách nhân viên đã hỗ trợ tìm kiếm, nên chi tiết một ticket dùng lại đúng
  // nguồn dữ liệu đó thay vì thêm một endpoint chỉ để đọc một dòng.
  const load = useCallback(async () => {
    const page = await getStaffComplaints(session.sessionToken, { search: ticketId });
    return page.complaints.find((item) => item.ticketId === ticketId) ?? null;
  }, [session.sessionToken, ticketId]);

  const { data: complaint, error, loading, reload } = useAsyncData(load);

  const loadTranscript = useCallback(
    () => getTicketConversation(ticketId, session.sessionToken),
    [session.sessionToken, ticketId],
  );
  const { data: transcript, error: transcriptError } = useAsyncData(loadTranscript);
  const loadSummary = useCallback(async () => {
    if (!transcript || transcript.phase === "OPEN") return null;
    return getConversationSummary(transcript.conversationId, session.sessionToken);
  }, [session.sessionToken, transcript]);
  const { data: summary, error: summaryError } = useAsyncData(transcript ? loadSummary : null);

  const submit = useCallback(
    async (payload: {
      action: ManualReviewAction;
      note: string;
      category?: ComplaintCategory;
      reasonCode?: string;
      clauseCode?: string;
    }) => {
      const result = await reviewManualComplaint(ticketId, session.sessionToken, payload);
      toast.success(result.message);
      await reload();
    },
    [reload, session.sessionToken, ticketId, toast],
  );

  if (loading && !complaint) {
    return (
      <div className="page">
        <Skeleton lines={8} />
      </div>
    );
  }

  if (error || !complaint) {
    return (
      <div className="page">
        <Alert title="Không mở được khiếu nại">
          {error ?? `Không tìm thấy yêu cầu ${ticketId}.`}
        </Alert>
        <div className="page-actions">
          <Button variant="secondary" onClick={() => router.push("/nhan-vien/khieu-nai")}>
            Về danh sách
          </Button>
        </div>
      </div>
    );
  }

  const sla = formatCountdown(complaint.slaDeadline);

  return (
    <div className="page">
      <div className="case-topline">
        <AppLink className="back-link" href="/nhan-vien/khieu-nai">
          ← Danh sách khiếu nại
        </AppLink>
        {complaint.slaDeadline ? (
          <span className={sla.overdue ? "sla-overdue" : sla.urgent ? "sla-urgent" : undefined}>
            Hạn xử lý: <strong>{sla.label}</strong>
          </span>
        ) : null}
      </div>

      <div className="page-heading">
        <div>
          <span className="eyebrow">Chi tiết khiếu nại</span>
          <h1>{complaint.ticketId}</h1>
          <p>
            {complaint.customerName ?? complaint.customerId}
            {complaint.customerPhone ? ` · ${complaint.customerPhone}` : ""}
            {complaint.txId ? ` · giao dịch ${complaint.txId}` : ""}
          </p>
        </div>
        <Badge tone={stateTone(complaint.state)}>{staffStateLabel(complaint.state)}</Badge>
      </div>

      <div className="case-layout">
        <div className="decision-column">
          <section className="decision-card">
            <span className="decision-index" aria-hidden="true">
              01
            </span>
            <div>
              <h2>Nội dung yêu cầu</h2>
              <dl className="detail-grid">
                <div>
                  <dt>Loại khiếu nại</dt>
                  <dd>
                    {complaint.category
                      ? (CATEGORY_LABEL[complaint.category] ?? complaint.category)
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Lý do khách chọn</dt>
                  <dd>
                    {complaint.reasonCode
                      ? (REASON_LABEL[complaint.reasonCode] ?? complaint.reasonCode)
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Kết luận điều tra</dt>
                  <dd>
                    {complaint.classification
                      ? (CLASSIFICATION_LABEL[complaint.classification] ?? complaint.classification)
                      : "Chưa phân loại"}
                  </dd>
                </div>
                <div>
                  <dt>Căn cứ chính sách</dt>
                  <dd>{complaint.clauseCode ?? "—"}</dd>
                </div>
                <div>
                  <dt>Gửi lúc</dt>
                  <dd>{formatDateTime(complaint.createdAt)}</dd>
                </div>
                <div>
                  <dt>Cập nhật</dt>
                  <dd>{formatDateTime(complaint.updatedAt)}</dd>
                </div>
                {complaint.amount !== null ? (
                  <div>
                    <dt>Số tiền đề xuất</dt>
                    <dd>{formatMoney(complaint.amount)}</dd>
                  </div>
                ) : null}
                {complaint.appealCount > 0 ? (
                  <div>
                    <dt>Đã khiếu nại lại</dt>
                    <dd>{complaint.appealCount} lần</dd>
                  </div>
                ) : null}
              </dl>

              {complaint.proposalId ? (
                <p className="section-note">
                  Ca này đã có đề xuất hoàn tiền.{" "}
                  <AppLink href={`/nhan-vien/ho-so/${complaint.proposalId}`}>
                    Mở hồ sơ quyết định {complaint.proposalId} →
                  </AppLink>
                </p>
              ) : null}
            </div>
          </section>

          <ConversationEvidence
            transcript={transcript}
            transcriptError={transcriptError}
            summary={summary?.body ?? null}
            summaryError={summaryError}
          />

          <ManualReviewPanel complaint={complaint} onSubmit={submit} />
        </div>

        <aside className="timeline-card">
          <h2>Truy vết</h2>
          <p className="muted-note">
            Toàn bộ vết xử lý của yêu cầu này nằm trong nhật ký truy vết, tra bằng chính mã{" "}
            {complaint.ticketId}.
          </p>
          {session.roleLevel >= 4 ? (
            <AppLink className="button button-secondary" href="/nhan-vien/audit">
              Mở nhật ký truy vết
            </AppLink>
          ) : (
            <p className="muted-note">
              Nhật ký truy vết dành cho cấp L4 và bộ phận an ninh. Thẩm quyền hiện tại: {session.tier}.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}

export default function StaffTicketPage() {
  const params = useParams<{ ticketId: string }>();
  const ticketId = String(params?.ticketId ?? "");
  return <StaffShell>{(session) => <TicketView session={session} ticketId={ticketId} />}</StaffShell>;
}

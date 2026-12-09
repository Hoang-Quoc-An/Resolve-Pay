"use client";

import { formatDateTime } from "../../../lib/format";
import type { ConversationTranscript } from "../../../types";
import { Alert, Badge } from "../../components/ui";

const ROLE_LABEL: Record<ConversationTranscript["messages"][number]["role"], string> = {
  customer: "Khách hàng",
  agent: "Trợ lý",
  system: "Hệ thống",
};

/**
 * ADR-009 / I16 nằm trong component này, để test UI khóa thẳng invariant:
 * summary không có transcript đầy đủ cạnh nó thì không được phép xuất hiện.
 */
export function ConversationEvidence({
  transcript,
  transcriptError,
  summary,
  summaryError,
}: {
  transcript: ConversationTranscript | null;
  transcriptError: string | null;
  summary: string | null;
  summaryError: string | null;
}) {
  if (!transcript || transcriptError) return null;

  return (
    <section className="decision-card conversation-evidence">
      <span className="decision-index" aria-hidden="true">
        02
      </span>
      <div>
        <h2>Hội thoại với khách hàng</h2>
        <p className="muted-note">
          Transcript gốc là bằng chứng. Mỗi lượt chat có mã tham chiếu để ghi vào ghi chú phê duyệt.
        </p>
        {summaryError ? (
          <Alert tone="warning" title="Chưa tải được tóm tắt AI">
            {summaryError} Transcript gốc bên dưới vẫn là căn cứ để xử lý hồ sơ.
          </Alert>
        ) : null}
        {summary ? (
          <div className="conversation-summary" aria-label="Tóm tắt do AI tạo">
            <Badge tone="info">AI tóm tắt</Badge>
            <p>{summary}</p>
          </div>
        ) : null}
        <ol className="conversation-transcript" aria-label="Transcript đầy đủ">
          {transcript.messages.map((message) => (
            <li key={message.messageId}>
              <div>
                <strong>{ROLE_LABEL[message.role]}</strong>
                <code>{message.messageId}</code>
                <time>{formatDateTime(message.createdAt)}</time>
              </div>
              <p>{message.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

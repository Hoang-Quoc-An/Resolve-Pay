import type { RefObject } from "react";

import type { ConversationMessage, IntakeAction, IntakeTurn, PolicyTurn } from "../../../lib/api";
import { Alert, Button } from "../../components/ui";
import { AssistantMarkdown } from "./AssistantMarkdown";

export type AssistantMode = "complaint" | "policy";

export function AssistantTranscript({
  mode, messages, intake, citations, locked, ticketId, loading, transcriptRef, onScroll, onAction,
}: {
  mode: AssistantMode;
  messages: ConversationMessage[];
  intake: IntakeTurn | null;
  citations: PolicyTurn["citations"];
  locked: boolean;
  ticketId?: string | null;
  loading: boolean;
  transcriptRef: RefObject<HTMLDivElement | null>;
  onScroll: () => void;
  onAction: (action: IntakeAction) => void;
}) {
  const welcome = mode === "complaint"
    ? "Hãy mô tả sự cố. Trợ lý sẽ hỏi bổ sung, xác nhận loại và giao dịch trước khi gửi khiếu nại."
    : "Mình chỉ giải đáp về chính sách, điều kiện tiếp nhận, thời hạn và quy trình xử lý khiếu nại.";

  return <div ref={transcriptRef} onScroll={onScroll} className="chat-messages" role="log" aria-label="Trao đổi với trợ lý">
    {!messages.length ? <div className="chat-bubble chat-bubble-system"><div className="chat-bubble-label">Hệ thống</div><div className="chat-bubble-body">{welcome}</div></div> : null}
    {messages.map((message) => <div key={message.message_id} className={`chat-bubble chat-bubble-${message.role}`}><div className="chat-bubble-label">{message.role === "customer" ? "Bạn" : message.role === "agent" ? "Trợ lý" : "Hệ thống"}</div><div className="chat-bubble-body">{mode === "policy" && message.role === "agent" ? <AssistantMarkdown>{message.body}</AssistantMarkdown> : message.body}</div></div>)}
    {mode === "policy" && citations.length ? <div className="assistant-citations">{citations.map((item) => <small key={`${item.clause_code}-${item.page ?? ""}`}>Căn cứ: {item.clause_code}{item.source_doc ? ` · ${item.source_doc}` : ""}{item.page ? ` · trang ${item.page}` : ""}{item.excerpt ? ` — ${item.excerpt}` : ""}</small>)}</div> : null}
    {mode === "complaint" && intake?.next_actions.length ? <div className="chat-action-panel assistant-result"><p>{intake.confirmation ? "Vui lòng kiểm tra lại thông tin trước khi gửi khiếu nại." : "Chọn một phương án để tiếp tục."}</p><div className="chat-action-buttons">{intake.next_actions.map((action, index) => <Button key={`${action.kind}-${action.tx_id ?? action.value ?? index}`} size="sm" variant={action.kind === "confirm" ? "secondary" : "ghost"} onClick={() => onAction(action)} disabled={loading}>{action.label}</Button>)}</div></div> : null}
    {locked ? <Alert tone="info" title="Đoạn chat đang chờ xử lý">{ticketId ? `Khiếu nại ${ticketId} đã được ghi nhận. Kết quả sẽ được cập nhật trong cuộc trò chuyện này.` : "Đoạn chat đã kết thúc."}</Alert> : null}
  </div>;
}

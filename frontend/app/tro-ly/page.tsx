"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AssistantTranscript } from "../features/assistant/AssistantTranscript";
import { confirmIntake, createConversation, getLatestConversation, runIntakeTurn, runPolicyTurn, type ConversationView, type IntakeAction, type IntakeTurn, type PolicyTurn } from "../../lib/api";
import { useCustomerSession, useHydrated } from "../../lib/hooks";
import { CustomerShell } from "../components/CustomerShell";
import { Alert, Button, Skeleton } from "../components/ui";

type Mode = "complaint" | "policy";
type Kind = "complaint_intake" | "policy_qa";
const kindFor = (mode: Mode): Kind => mode === "complaint" ? "complaint_intake" : "policy_qa";

export default function AssistantHubPage() {
  const session = useCustomerSession(); const hydrated = useHydrated(); const router = useRouter(); const params = useSearchParams();
  const [mode, setMode] = useState<Mode>(params.get("mode") === "complaint" ? "complaint" : "policy");
  const [conversations, setConversations] = useState<Partial<Record<Mode, ConversationView>>>({});
  const [intake, setIntake] = useState<IntakeTurn | null>(null);
  const [citations, setCitations] = useState<PolicyTurn["citations"]>([]);
  const [input, setInput] = useState(""); const [loading, setLoading] = useState(false); const [error, setError] = useState<string | null>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const shouldFollowRef = useRef(true);
  const conversation = conversations[mode]; const messages = conversation?.messages ?? [];

  async function resume(target: Mode) {
    if (!session) return; setLoading(true); setError(null);
    try {
      const current = await getLatestConversation(session.sessionToken, kindFor(target));
      setConversations((prev) => ({ ...prev, [target]: current })); setIntake(null); setCitations([]);
    } catch (err) {
      const detail = err instanceof Error ? err.message : "";
      if (detail.includes("CONVERSATION_NOT_FOUND") || detail.includes("404")) {
        const created = await createConversation(session.sessionToken, kindFor(target));
        setConversations((prev) => ({ ...prev, [target]: created })); setIntake(null); setCitations([]);
      } else setError(detail || "Không thể tải cuộc trò chuyện.");
    } finally { setLoading(false); }
  }

  function applyIntake(result: IntakeTurn) {
    setIntake(result);
    setConversations((prev) => ({ ...prev, complaint: { ...(prev.complaint as ConversationView), conversation_id: result.conversation_id, phase: result.phase, can_send_message: result.can_send_message, ticket_id: result.ticket_id, messages: result.messages } }));
  }

  async function submit() {
    const text = input.trim(); if (!text || loading || !session || !conversation?.can_send_message) return;
    setLoading(true); setError(null); setInput("");
    try {
      if (mode === "complaint") applyIntake(await runIntakeTurn(conversation.conversation_id, session.sessionToken, { text }));
      else {
        const result = await runPolicyTurn(conversation.conversation_id, session.sessionToken, text);
        setConversations((prev) => ({ ...prev, policy: { ...(prev.policy as ConversationView), conversation_id: result.conversation_id, phase: result.phase, can_send_message: result.can_send_message, messages: result.messages } })); setCitations(result.citations);
      }
    } catch (err) { setError(err instanceof Error ? err.message : "Không thể gửi tin nhắn."); }
    finally { setLoading(false); }
  }

  async function chooseAction(action: IntakeAction) {
    if (!session || !conversation || loading) return; setLoading(true); setError(null);
    try {
      if (action.kind === "confirm") {
        if (!action.confirmation_token) throw new Error("Thiếu mã xác nhận. Vui lòng thử lại.");
        applyIntake(await confirmIntake(conversation.conversation_id, session.sessionToken, action.confirmation_token));
      } else applyIntake(await runIntakeTurn(conversation.conversation_id, session.sessionToken, { action: { kind: action.kind, tx_id: action.tx_id, field: action.field, value: action.value } }));
    } catch (err) { setError(err instanceof Error ? err.message : "Không thể cập nhật tiếp nhận."); }
    finally { setLoading(false); }
  }

  async function newConversation() {
    if (!session || loading) return; setLoading(true); setError(null);
    try { const created = await createConversation(session.sessionToken, kindFor(mode)); setConversations((prev) => ({ ...prev, [mode]: created })); setIntake(null); setCitations([]); setInput(""); }
    catch (err) { setError(err instanceof Error ? err.message : "Không thể mở cuộc trò chuyện mới."); }
    finally { setLoading(false); }
  }

  useEffect(() => { if (hydrated && !session) router.replace("/xac-thuc?next=%2Ftro-ly"); }, [hydrated, router, session]);
  useEffect(() => { if (session) queueMicrotask(() => void resume(mode)); /* load only the selected server-backed thread */ // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.sessionToken, mode]);
  useEffect(() => {
    if (shouldFollowRef.current && typeof messagesRef.current?.scrollTo === "function") {
      messagesRef.current.scrollTo({ top: messagesRef.current.scrollHeight, behavior: "smooth" });
    }
  }, [messages.length, loading, intake]);

  function onTranscriptScroll() {
    const panel = messagesRef.current;
    if (panel) shouldFollowRef.current = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 72;
  }

  if (!hydrated || !session) return <CustomerShell><div className="page"><Skeleton lines={6} /></div></CustomerShell>;
  const locked = conversation && !conversation.can_send_message;
  return <CustomerShell><div className="chat-page assistant-hub">
    <div className="chat-header"><div className="chat-header-left"><button type="button" className="chat-back-btn" onClick={() => router.push("/")} aria-label="Về trang chủ">←</button><div><h1 className="chat-title">Trợ lý AI &amp; Hỏi đáp</h1><p className="assistant-subtitle">Mỗi cuộc trò chuyện được lưu riêng, chỉ trong đúng luồng hỗ trợ này.</p></div></div><Button size="sm" variant="ghost" onClick={() => void newConversation()} disabled={loading}>Cuộc trò chuyện mới</Button></div>
    <div className="assistant-tabs" role="tablist" aria-label="Loại hỗ trợ"><button type="button" role="tab" aria-selected={mode === "complaint"} className={mode === "complaint" ? "active" : ""} onClick={() => { setMode("complaint"); setInput(""); setError(null); }}>Hỗ trợ tạo khiếu nại</button><button type="button" role="tab" aria-selected={mode === "policy"} className={mode === "policy" ? "active" : ""} onClick={() => { setMode("policy"); setInput(""); setError(null); }}>Tra cứu chính sách</button></div>
    <AssistantTranscript mode={mode} messages={messages} intake={intake} citations={citations} locked={Boolean(locked)} ticketId={conversation?.ticket_id} loading={loading} transcriptRef={messagesRef} onScroll={onTranscriptScroll} onAction={(action) => void chooseAction(action)} />
    {error ? <Alert>{error}</Alert> : null}
    <div className="chat-input-area"><input className="chat-input" value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => event.key === "Enter" && void submit()} maxLength={5000} disabled={Boolean(locked)} placeholder={mode === "complaint" ? "Mô tả sự cố giao dịch của bạn..." : "Ví dụ: thời hạn tra soát là bao lâu?"} aria-label="Nhập câu hỏi" /><Button size="sm" onClick={() => void submit()} disabled={!input.trim() || Boolean(locked)} loading={loading}>Gửi</Button></div>
  </div></CustomerShell>;
}

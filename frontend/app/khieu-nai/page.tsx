"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { createComplaint, dispatchTicket, getRecentTransactions } from "../../lib/api";
import { useAsyncData, useCustomerSession, useHydrated } from "../../lib/hooks";
import type { ComplaintDraft } from "../../types";
import { OfflineNotice, useBackendState } from "../components/BackendStatus";
import { CustomerShell } from "../components/CustomerShell";
import { useToast } from "../components/Toast";
import { Alert, Skeleton } from "../components/ui";
import { ComplaintForm } from "../features/complaints/ComplaintForm";
import { takeAssistantComplaintDraft } from "../../lib/assistantDraft";

function maskPhone(phone: string): string {
  return phone.length > 6 ? `${phone.slice(0, 4)}•••${phone.slice(-3)}` : phone;
}

export default function ComplaintPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const toast = useToast();
  const backendState = useBackendState();
  const session = useCustomerSession();
  const hydrated = useHydrated();
  const [assistantDraft, setAssistantDraft] = useState<{ category: ComplaintDraft["category"]; note: string } | null>(null);

  useEffect(() => {
    // sessionStorage chỉ tồn tại sau hydrate; draft được dùng một lần khi từ trợ lý trở về form.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setAssistantDraft(takeAssistantComplaintDraft());
  }, []);

  useEffect(() => {
    if (hydrated && !session) router.replace("/xac-thuc?next=%2Fkhieu-nai");
  }, [hydrated, router, session]);

  const loadTransactions = useCallback(
    () => (session ? getRecentTransactions(session.accountId, session.sessionToken) : Promise.resolve([])),
    [session],
  );
  const { data: transactions, error, loading } = useAsyncData(session ? loadTransactions : null);

  const submit = useCallback(
    async (draft: ComplaintDraft) => {
      if (!session) return;
      const created = await createComplaint(draft, session.sessionToken);

      // Lý do "khác" được định tuyến thẳng sang chờ chuyên viên ngay lúc tiếp
      // nhận; chỉ ticket ở trạng thái NEW mới cần kích hoạt engine điều tra.
      if (created.state === "NEW") {
        await dispatchTicket(created.ticket_id);
      }

      toast.success(`Đã tiếp nhận yêu cầu ${created.ticket_id}.`);
      router.push(`/theo-doi/${created.ticket_id}`);
    },
    [router, session, toast],
  );

  return (
    <CustomerShell>
      {backendState === "offline" ? (
        <div className="page page-narrow">
          <OfflineNotice />
        </div>
      ) : !session || loading ? (
        <div className="page">
          <Skeleton lines={8} />
        </div>
      ) : (
        <>
          <div className="page page-narrow" style={{ paddingBottom: 0 }}>
            <div className="chat-toggle-banner">
              <span>💬 Bạn muốn mô tả sự cố bằng lời?</span>
              <button
                type="button"
                className="button button-secondary button-sm"
                onClick={() => router.push("/khieu-nai/chat")}
              >
                Trò chuyện với trợ lý
              </button>
            </div>
          </div>
          {error ? (
            <div className="page page-narrow">
              <Alert>{error}</Alert>
            </div>
          ) : null}
          <ComplaintForm
            transactions={transactions ?? []}
            maskedPhone={maskPhone(session.phoneNumber)}
            initialTransaction={(transactions ?? []).find((transaction) => transaction.txId === searchParams.get("tx_id")) ?? null}
            initialCategory={assistantDraft?.category}
            initialNote={assistantDraft?.note}
            onSubmit={submit}
            onCancel={() => router.push("/")}
          />
        </>
      )}
    </CustomerShell>
  );
}

"use client";

import { AppLink } from "../../components/AppLink";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect } from "react";
import { getTicket, submitAppeal } from "../../../lib/api";
import { useAsyncData, useCustomerSession, useHydrated, useInterval } from "../../../lib/hooks";
import { OfflineNotice, useBackendState } from "../../components/BackendStatus";
import { CustomerShell } from "../../components/CustomerShell";
import { useToast } from "../../components/Toast";
import { Alert, Button, Skeleton } from "../../components/ui";
import { SETTLED_STATES, TicketProgress } from "../../features/tracking/TicketProgress";

const POLL_INTERVAL_MS = 5000;

export default function TicketTrackingPage() {
  const params = useParams<{ ticketId: string }>();
  const ticketId = String(params?.ticketId ?? "");
  const router = useRouter();
  const toast = useToast();
  const backendState = useBackendState();
  const session = useCustomerSession();
  const hydrated = useHydrated();

  useEffect(() => {
    if (hydrated && !session) {
      router.replace(`/xac-thuc?next=${encodeURIComponent(`/theo-doi/${ticketId}`)}`);
    }
  }, [hydrated, router, session, ticketId]);

  const loadTicket = useCallback(
    () => getTicket(ticketId, session!.sessionToken),
    [session, ticketId],
  );
  const { data: ticket, error, loading, reload } = useAsyncData(
    session && ticketId ? loadTicket : null,
  );

  // Điều tra chạy nền, nên tiến trình được làm mới cho tới khi ticket có kết quả.
  const settled = !ticket || SETTLED_STATES.has(ticket.state);
  useInterval(() => void reload(), settled || error ? null : POLL_INTERVAL_MS);

  const appeal = useCallback(async () => {
    if (!session || !ticket) return;
    try {
      const result = await submitAppeal(ticket.ticketId, session.sessionToken);
      toast.success(`Đã gửi đề nghị xem xét lại. Hồ sơ chuyển cấp ${result.recommended_tier}.`);
      await reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không gửi được đề nghị xem xét lại.");
    }
  }, [reload, session, ticket, toast]);

  return (
    <CustomerShell>
      <div className="page">
        <div className="page-heading">
          <div>
            <AppLink className="back-link" href="/theo-doi">
              ← Tra cứu yêu cầu khác
            </AppLink>
            <span className="eyebrow">Theo dõi yêu cầu</span>
            <h1>Tiến trình xử lý</h1>
          </div>
        </div>

        {backendState === "offline" ? <OfflineNotice /> : null}

        {loading && !ticket ? (
          <Skeleton lines={8} />
        ) : error && !ticket ? (
          <>
            <Alert title="Không mở được yêu cầu">{error}</Alert>
            <div className="page-actions">
              <Button variant="secondary" onClick={() => router.push("/theo-doi")}>
                Nhập mã khác
              </Button>
            </div>
          </>
        ) : ticket ? (
          <TicketProgress
            ticket={ticket}
            live={backendState === "online"}
            onAppeal={appeal}
            onRefresh={() => void reload()}
            footer={<Button onClick={() => router.push("/")}>Về trang chủ</Button>}
          />
        ) : null}
      </div>
    </CustomerShell>
  );
}

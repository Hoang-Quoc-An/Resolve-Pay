"use client";

import { AppLink } from "../components/AppLink";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { getMyComplaints } from "../../lib/api";
import { CATEGORY_LABEL, formatDateTime, formatMoney, stateTone } from "../../lib/format";
import { useAsyncData, useCustomerSession, useHydrated } from "../../lib/hooks";
import type { StateGroup } from "../../types";
import { OfflineNotice, useBackendState } from "../components/BackendStatus";
import { CustomerShell } from "../components/CustomerShell";
import { Alert, Badge, Button, EmptyState, Field, Skeleton } from "../components/ui";

type CustomerTab = "all" | "dang_xu_ly" | "da_giai_quyet";

const TABS: Array<{ id: CustomerTab; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "dang_xu_ly", label: "Đang xử lý" },
  { id: "da_giai_quyet", label: "Đã có kết quả" },
];

/** Ca chờ chuyên viên vẫn là "đang xử lý" dưới góc nhìn của khách hàng. */
function customerTab(group: StateGroup): Exclude<CustomerTab, "all"> {
  return group === "da_giai_quyet" ? "da_giai_quyet" : "dang_xu_ly";
}

/** Nhãn ngắn trên thẻ; câu đầy đủ của backend hiển thị ở trang chi tiết. */
function customerBadge(item: { stateGroup: StateGroup; state: string }): string {
  if (item.stateGroup === "da_giai_quyet") {
    return item.state === "EXECUTED"
      ? "Đã hoàn tiền"
      : item.state === "REJECTED"
        ? "Chưa được chấp thuận"
        : "Đã có kết quả";
  }
  return "Đang xử lý";
}

export default function MyComplaintsPage() {
  const router = useRouter();
  const backendState = useBackendState();
  const session = useCustomerSession();
  const hydrated = useHydrated();
  const [tab, setTab] = useState<CustomerTab>("all");
  const [lookupId, setLookupId] = useState("");
  const [lookupError, setLookupError] = useState("");

  useEffect(() => {
    if (hydrated && !session) router.replace("/xac-thuc?next=%2Ftheo-doi");
  }, [hydrated, router, session]);

  const loadComplaints = useCallback(
    () => getMyComplaints(session!.sessionToken),
    [session],
  );
  const { data, error, loading } = useAsyncData(session ? loadComplaints : null);

  const complaints = useMemo(() => data ?? [], [data]);
  const visible = useMemo(
    () => (tab === "all" ? complaints : complaints.filter((item) => customerTab(item.stateGroup) === tab)),
    [complaints, tab],
  );

  const counts = useMemo(() => {
    const next: Record<string, number> = { all: complaints.length };
    for (const item of complaints) {
      const key = customerTab(item.stateGroup);
      next[key] = (next[key] ?? 0) + 1;
    }
    return next;
  }, [complaints]);

  function lookup(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = lookupId.trim().toUpperCase();
    if (!/^TCK-[A-Z0-9-]{4,}$/.test(trimmed)) {
      setLookupError("Mã yêu cầu có dạng TCK-XXXXXXXX.");
      return;
    }
    router.push(`/theo-doi/${trimmed}`);
  }

  return (
    <CustomerShell>
      <div className="page">
        <div className="page-heading">
          <div>
            <AppLink className="back-link" href="/">
              ← Về trang chủ
            </AppLink>
            <span className="eyebrow">Theo dõi</span>
            <h1>Khiếu nại của tôi</h1>
            <p>Toàn bộ yêu cầu bạn đã gửi, kèm trạng thái xử lý mới nhất.</p>
          </div>
          <AppLink className="button button-primary" href="/khieu-nai">
            Gửi khiếu nại mới
          </AppLink>
        </div>

        {backendState === "offline" ? <OfflineNotice /> : null}
        {error ? <Alert>{error}</Alert> : null}

        <div className="tabs" role="tablist" aria-label="Lọc theo trạng thái">
          {TABS.map((item) => (
            <button
              type="button"
              role="tab"
              key={item.id}
              aria-selected={tab === item.id}
              className={tab === item.id ? "active" : ""}
              onClick={() => setTab(item.id)}
            >
              {item.label} ({counts[item.id] ?? 0})
            </button>
          ))}
        </div>

        {loading && !data ? (
          <Skeleton lines={5} />
        ) : !visible.length ? (
          <EmptyState
            title={complaints.length ? "Không có yêu cầu trong mục này" : "Bạn chưa gửi khiếu nại nào"}
            description={
              complaints.length
                ? "Chọn mục khác để xem các yêu cầu còn lại."
                : "Khi bạn gửi khiếu nại, toàn bộ tiến trình xử lý sẽ hiện tại đây."
            }
            action={
              complaints.length ? undefined : (
                <AppLink className="button button-primary" href="/khieu-nai">
                  Gửi khiếu nại đầu tiên
                </AppLink>
              )
            }
          />
        ) : (
          <ul className="complaint-cards">
            {visible.map((item) => (
              <li key={item.ticketId}>
                <AppLink className="complaint-card" href={`/theo-doi/${item.ticketId}`}>
                  <div className="complaint-card-head">
                    <div>
                      <strong>{item.ticketId}</strong>
                      <small>
                        {item.category ? (CATEGORY_LABEL[item.category] ?? item.category) : "—"}
                        {item.txId ? ` · giao dịch ${item.txId}` : ""}
                      </small>
                    </div>
                    <Badge tone={stateTone(item.state)}>{customerBadge(item)}</Badge>
                  </div>
                  <dl className="complaint-card-meta">
                    <div>
                      <dt>Gửi lúc</dt>
                      <dd>{formatDateTime(item.createdAt)}</dd>
                    </div>
                    <div>
                      <dt>Cập nhật</dt>
                      <dd>{formatDateTime(item.updatedAt)}</dd>
                    </div>
                    {item.amount !== null ? (
                      <div>
                        <dt>Số tiền đề xuất</dt>
                        <dd>{formatMoney(item.amount)}</dd>
                      </div>
                    ) : null}
                  </dl>
                  <span className="card-link">Xem tiến trình →</span>
                </AppLink>
              </li>
            ))}
          </ul>
        )}

        <section className="section-block">
          <div className="section-heading">
            <div>
              <span className="eyebrow">Tra cứu</span>
              <h2>Tra bằng mã yêu cầu</h2>
            </div>
          </div>
          <form className="inline-lookup" onSubmit={lookup} noValidate>
            <Field label="Mã yêu cầu" error={lookupError || undefined}>
              <input
                value={lookupId}
                onChange={(event) => {
                  setLookupId(event.target.value);
                  setLookupError("");
                }}
                placeholder="TCK-A1B2C3D4"
                autoComplete="off"
              />
            </Field>
            <Button type="submit">Tra cứu</Button>
          </form>
        </section>
      </div>
    </CustomerShell>
  );
}

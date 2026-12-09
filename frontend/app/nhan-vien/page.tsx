"use client";

import { useCallback, useMemo, useState } from "react";
import { getApprovalQueue } from "../../lib/api";
import { formatMoney } from "../../lib/format";
import { useAsyncData, useInterval, useNow } from "../../lib/hooks";
import type { QueueItem, StaffSession, StaffTier } from "../../types";
import { OfflineNotice, useBackendState } from "../components/BackendStatus";
import { StaffShell } from "../components/StaffShell";
import { Alert, Button, Skeleton, StatCard } from "../components/ui";
import { QueueTable } from "../features/approvals/QueueTable";

const ALL_TIERS: StaffTier[] = ["L1", "L2", "L3", "L4"];
const REFRESH_INTERVAL_MS = 20000;

function QueueView({ session }: { session: StaffSession }) {
  const backendState = useBackendState();
  const now = useNow();
  const [tierFilter, setTierFilter] = useState<"all" | StaffTier>("all");
  const [search, setSearch] = useState("");
  const [scope, setScope] = useState<"mine" | "restricted">("mine");

  const loadQueue = useCallback(async (): Promise<QueueItem[]> => {
    const groups = await Promise.all(
      ALL_TIERS.map((tier) => getApprovalQueue(tier, session.sessionToken)),
    );
    return groups.flat();
  }, [session.sessionToken]);

  const { data, error, loading, reload } = useAsyncData(loadQueue);
  useInterval(() => void reload(), REFRESH_INTERVAL_MS);

  const items = useMemo(() => data ?? [], [data]);

  const visible = useMemo(() => {
    const query = search.trim().toLowerCase();
    return items.filter((item) => {
      const matchesScope = scope === "mine" ? item.canApprove : !item.canApprove;
      const matchesTier = tierFilter === "all" || item.recommendedTier === tierFilter;
      const matchesSearch =
        !query ||
        `${item.proposalId} ${item.ticketId} ${item.customerId ?? ""}`.toLowerCase().includes(query);
      return matchesScope && matchesTier && matchesSearch;
    });
  }, [items, scope, search, tierFilter]);

  const stats = useMemo(() => {
    const mine = items.filter((item) => item.canApprove);
    return {
      mine: mine.length,
      restricted: items.length - mine.length,
      total: mine.reduce((sum, item) => sum + item.amount, 0),
    };
  }, [items]);

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Phê duyệt có người quyết định</span>
          <h1>Hàng chờ phê duyệt</h1>
          <p>
            Hồ sơ do hệ điều tra tự động dựng và định tuyến theo hạn mức, rủi ro và tần suất khiếu nại.
            Không hồ sơ nào được chi trả trước khi có quyết định của người duyệt.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void reload()} loading={loading && !!data}>
          Làm mới
        </Button>
      </div>

      {backendState === "offline" ? <OfflineNotice /> : null}

      <div className="stat-row">
        <StatCard label="Chờ bạn duyệt" value={stats.mine} note={`Thẩm quyền ${session.tier}`} />
        <StatCard
          label="Ngoài thẩm quyền"
          value={stats.restricted}
          note="Xem được để nắm tình huống, không thao tác"
        />
        <StatCard label="Tổng giá trị chờ bạn duyệt" value={formatMoney(stats.total)} />
      </div>

      <div className="tabs" role="tablist" aria-label="Phạm vi hàng chờ">
        <button
          type="button"
          role="tab"
          aria-selected={scope === "mine"}
          className={scope === "mine" ? "active" : ""}
          onClick={() => setScope("mine")}
        >
          Chờ tôi duyệt ({stats.mine})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={scope === "restricted"}
          className={scope === "restricted" ? "active" : ""}
          onClick={() => setScope("restricted")}
        >
          Ngoài thẩm quyền ({stats.restricted})
        </button>
      </div>

      <div className="filter-bar">
        <label className="search-field">
          <span className="sr-only">Tìm hồ sơ</span>
          <span aria-hidden="true">⌕</span>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Tìm theo mã hồ sơ, mã yêu cầu hoặc khách hàng"
          />
        </label>
        <label>
          <span className="sr-only">Lọc theo cấp duyệt</span>
          <select
            value={tierFilter}
            onChange={(event) => setTierFilter(event.target.value as "all" | StaffTier)}
          >
            <option value="all">Tất cả cấp</option>
            {ALL_TIERS.map((tier) => (
              <option key={tier} value={tier}>
                Cấp {tier}
              </option>
            ))}
          </select>
        </label>
        <span className="result-count">{visible.length} hồ sơ</span>
      </div>

      {error ? <Alert>{error}</Alert> : null}

      {loading && !data ? (
        <Skeleton lines={6} />
      ) : (
        <QueueTable
          items={visible}
          now={now}
          emptyTitle={
            scope === "mine" ? "Không có hồ sơ chờ bạn duyệt" : "Không có hồ sơ ngoài thẩm quyền"
          }
          emptyDescription={
            scope === "mine"
              ? "Hồ sơ mới xuất hiện tại đây ngay khi hệ điều tra dựng xong đề xuất."
              : "Hiện không có hồ sơ nào vượt quá thẩm quyền của bạn."
          }
        />
      )}
    </div>
  );
}

export default function StaffQueuePage() {
  return <StaffShell>{(session) => <QueueView session={session} />}</StaffShell>;
}

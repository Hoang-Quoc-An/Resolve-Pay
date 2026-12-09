"use client";

import { useCallback, useMemo, useState } from "react";
import { getStaffComplaints } from "../../../lib/api";
import { STATE_GROUP_LABEL } from "../../../lib/format";
import { useAsyncData, useInterval, useNow } from "../../../lib/hooks";
import type { StaffSession, StateGroup } from "../../../types";
import { OfflineNotice, useBackendState } from "../../components/BackendStatus";
import { StaffShell } from "../../components/StaffShell";
import { Alert, Button, Skeleton, StatCard } from "../../components/ui";
import { ComplaintTable } from "../../features/complaints/ComplaintTable";

const REFRESH_INTERVAL_MS = 20000;

const TABS: Array<{ id: "all" | StateGroup; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "dang_xu_ly", label: STATE_GROUP_LABEL.dang_xu_ly },
  { id: "can_xu_ly_tay", label: STATE_GROUP_LABEL.can_xu_ly_tay },
  { id: "da_giai_quyet", label: STATE_GROUP_LABEL.da_giai_quyet },
];

function ComplaintsView({ session }: { session: StaffSession }) {
  const backendState = useBackendState();
  const now = useNow();
  const [tab, setTab] = useState<"all" | StateGroup>("all");
  const [search, setSearch] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");

  const load = useCallback(
    () =>
      getStaffComplaints(session.sessionToken, {
        group: tab === "all" ? undefined : tab,
        search: submittedSearch,
      }),
    [session.sessionToken, submittedSearch, tab],
  );

  const { data, error, loading, reload } = useAsyncData(load);
  useInterval(() => void reload(), REFRESH_INTERVAL_MS);

  const counts = useMemo(
    () => data?.counts ?? { dang_xu_ly: 0, can_xu_ly_tay: 0, da_giai_quyet: 0 },
    [data],
  );
  const total = counts.dang_xu_ly + counts.can_xu_ly_tay + counts.da_giai_quyet;

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Toàn bộ khiếu nại</span>
          <h1>Danh sách khiếu nại</h1>
          <p>
            Mọi yêu cầu trong hệ thống, kể cả những ca không sinh đề xuất hoàn tiền và vì thế không
            xuất hiện trong hàng chờ phê duyệt.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void reload()} loading={loading && !!data}>
          Làm mới
        </Button>
      </div>

      {backendState === "offline" ? <OfflineNotice /> : null}

      <div className="stat-row">
        <StatCard label="Tổng khiếu nại" value={total} />
        <StatCard
          label={STATE_GROUP_LABEL.dang_xu_ly}
          value={counts.dang_xu_ly}
          note="Hệ thống đang tự xử lý hoặc chờ duyệt"
        />
        <StatCard
          label={STATE_GROUP_LABEL.can_xu_ly_tay}
          value={counts.can_xu_ly_tay}
          note="Chờ chuyên viên can thiệp trực tiếp"
        />
        <StatCard label={STATE_GROUP_LABEL.da_giai_quyet} value={counts.da_giai_quyet} />
      </div>

      {data && !data.canSeeFraudCases ? (
        <Alert tone="info">
          Hồ sơ nghi vấn gian lận không hiển thị ở thẩm quyền {session.tier}. Chỉ cấp L4 và bộ phận an
          ninh xem được nhóm này.
        </Alert>
      ) : null}

      <div className="tabs" role="tablist" aria-label="Lọc theo nhóm trạng thái">
        {TABS.map((item) => (
          <button
            type="button"
            role="tab"
            key={item.id}
            aria-selected={tab === item.id}
            className={tab === item.id ? "active" : ""}
            onClick={() => setTab(item.id)}
          >
            {item.label}
            {item.id === "all" ? ` (${total})` : ` (${counts[item.id]})`}
          </button>
        ))}
      </div>

      <form
        className="filter-bar"
        onSubmit={(event) => {
          event.preventDefault();
          setSubmittedSearch(search);
        }}
      >
        <label className="search-field">
          <span className="sr-only">Tìm khiếu nại</span>
          <span aria-hidden="true">⌕</span>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Mã yêu cầu, mã giao dịch, tên hoặc số điện thoại khách"
          />
        </label>
        <Button type="submit" variant="secondary">
          Tìm
        </Button>
        {submittedSearch ? (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setSearch("");
              setSubmittedSearch("");
            }}
          >
            Xóa lọc
          </Button>
        ) : null}
        <span className="result-count">{data?.complaints.length ?? 0} kết quả</span>
      </form>

      {error ? <Alert>{error}</Alert> : null}

      {loading && !data ? (
        <Skeleton lines={6} />
      ) : (
        <ComplaintTable
          items={data?.complaints ?? []}
          now={now}
          emptyTitle={submittedSearch ? "Không tìm thấy khiếu nại phù hợp" : "Chưa có khiếu nại nào"}
          emptyDescription={
            submittedSearch
              ? "Thử tìm bằng mã yêu cầu, mã giao dịch hoặc số điện thoại của khách."
              : "Khiếu nại mới sẽ xuất hiện tại đây ngay khi khách hàng gửi."
          }
        />
      )}
    </div>
  );
}

export default function StaffComplaintsPage() {
  return <StaffShell>{(session) => <ComplaintsView session={session} />}</StaffShell>;
}

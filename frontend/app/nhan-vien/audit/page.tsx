"use client";

import { useCallback, useMemo, useState } from "react";
import { getTicketAudit } from "../../../lib/api";
import { actorKind, describeAction, formatDateTime } from "../../../lib/format";
import { useAsyncData } from "../../../lib/hooks";
import type { StaffSession } from "../../../types";
import { StaffShell } from "../../components/StaffShell";
import { Alert, Badge, Button, EmptyState, Field, Skeleton, StatCard } from "../../components/ui";

const ACTOR_FILTERS = ["Tất cả", "Khách hàng", "Trợ lý AI", "Nhân viên", "Hệ thống"] as const;
type ActorFilter = (typeof ACTOR_FILTERS)[number];

function AuditView({ session }: { session: StaffSession }) {
  const [ticketId, setTicketId] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [actorFilter, setActorFilter] = useState<ActorFilter>("Tất cả");
  const [expanded, setExpanded] = useState<string | null>(null);

  const authorised = session.roleLevel >= 4;

  const loadAudit = useCallback(
    () => getTicketAudit(submitted, session.sessionToken),
    [session.sessionToken, submitted],
  );
  const { data, error, loading } = useAsyncData(submitted ? loadAudit : null);

  const visible = useMemo(
    () =>
      (data?.entries ?? []).filter(
        (entry) => actorFilter === "Tất cả" || actorKind(entry.actor) === actorFilter,
      ),
    [actorFilter, data],
  );

  if (!authorised) {
    return (
      <div className="page">
        <div className="page-heading">
          <div>
            <span className="eyebrow">Nhật ký truy vết</span>
            <h1>Truy vết quyết định</h1>
          </div>
        </div>
        <Alert title="Bạn không có quyền xem nhật ký truy vết">
          Nhật ký truy vết chứa toàn bộ vết quyết định tài chính. Chỉ cấp L4 và bộ phận an ninh được
          truy cập. Thẩm quyền hiện tại của bạn là {session.tier}.
        </Alert>
      </div>
    );
  }

  return (
    <div className="page audit-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Nhật ký chỉ ghi thêm</span>
          <h1>Truy vết quyết định</h1>
          <p>
            Dựng lại toàn bộ dòng thời gian xử lý của một yêu cầu. Dữ liệu đầu vào nhạy cảm được lưu
            dưới dạng mã băm SHA-256 theo yêu cầu bảo vệ dữ liệu cá nhân.
          </p>
        </div>
        <Button variant="secondary" onClick={() => window.print()} disabled={!visible.length}>
          Xuất bản ghi
        </Button>
      </div>

      <form
        className="filter-bar"
        onSubmit={(event) => {
          event.preventDefault();
          const trimmed = ticketId.trim().toUpperCase();
          if (trimmed) {
            setExpanded(null);
            setSubmitted(trimmed);
          }
        }}
      >
        <Field label="Mã yêu cầu">
          <input
            value={ticketId}
            onChange={(event) => setTicketId(event.target.value)}
            placeholder="TCK-A1B2C3D4"
            autoComplete="off"
          />
        </Field>
        <Field label="Tác nhân">
          <select
            value={actorFilter}
            onChange={(event) => setActorFilter(event.target.value as ActorFilter)}
          >
            {ACTOR_FILTERS.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </Field>
        <Button type="submit" loading={loading} disabled={!ticketId.trim()}>
          Tra cứu
        </Button>
      </form>

      {error ? <Alert>{error}</Alert> : null}

      {data && !error ? (
        <div className="stat-row">
          <StatCard label="Yêu cầu" value={data.ticketId} />
          <StatCard
            label="Tổng sự kiện"
            value={data.totalEvents}
            note={`${visible.length} khớp bộ lọc`}
          />
          <StatCard label="Tính toàn vẹn" value="Chỉ ghi thêm" note="Không sửa, không xóa" />
        </div>
      ) : null}

      {loading ? (
        <Skeleton lines={6} />
      ) : !submitted ? (
        <EmptyState
          title="Nhập mã yêu cầu để bắt đầu"
          description="Nhật ký truy vết tra cứu theo từng yêu cầu để hạn chế truy cập dữ liệu ngoài phạm vi cần thiết."
        />
      ) : !visible.length && !error ? (
        <EmptyState
          title="Không có sự kiện phù hợp"
          description="Thử bỏ bộ lọc tác nhân hoặc kiểm tra lại mã yêu cầu."
        />
      ) : (
        <section className="audit-list" aria-label="Danh sách sự kiện truy vết">
          {visible.map((entry) => {
            const kind = actorKind(entry.actor);
            const open = expanded === entry.logId;
            return (
              <article className="audit-event" key={entry.logId}>
                <button
                  type="button"
                  className="audit-event-row"
                  onClick={() => setExpanded(open ? null : entry.logId)}
                  aria-expanded={open}
                >
                  <span className="actor-mark" aria-hidden="true">
                    {kind === "Khách hàng"
                      ? "KH"
                      : kind === "Trợ lý AI"
                        ? "AI"
                        : kind === "Hệ thống"
                          ? "HT"
                          : "NV"}
                  </span>
                  <span className="audit-time">{formatDateTime(entry.timestamp)}</span>
                  <span className="audit-action">
                    <strong>{describeAction(entry.action)}</strong>
                    <small>
                      {kind} · {entry.actor}
                    </small>
                  </span>
                  <span className="audit-summary-text">{entry.outputSummary}</span>
                  <span className="audit-expand" aria-hidden="true">
                    {open ? "−" : "+"}
                  </span>
                </button>

                {open ? (
                  <div className="audit-detail">
                    <div>
                      <span>Mã sự kiện</span>
                      <code>{entry.logId}</code>
                    </div>
                    <div>
                      <span>Mã băm đầu vào (SHA-256)</span>
                      <code className="hash">{entry.inputHash}</code>
                    </div>
                    {entry.approvalId ? (
                      <div>
                        <span>Lượt phê duyệt</span>
                        <code>{entry.approvalId}</code>
                      </div>
                    ) : null}
                    <div>
                      <span>Kết quả</span>
                      <p>{entry.outputSummary}</p>
                    </div>
                    <div>
                      <span>Tính toàn vẹn</span>
                      <Badge tone="success">Đã ghi, không sửa được</Badge>
                    </div>
                  </div>
                ) : null}
              </article>
            );
          })}
        </section>
      )}
    </div>
  );
}

export default function AuditPage() {
  return <StaffShell>{(session) => <AuditView session={session} />}</StaffShell>;
}

"use client";

import { AppLink } from "../../components/AppLink";
import {
  CATEGORY_LABEL,
  CLASSIFICATION_LABEL,
  formatCountdown,
  formatMoney,
  PROPOSAL_STATUS_LABEL,
  RISK_LABEL,
} from "../../../lib/format";
import type { QueueItem } from "../../../types";
import { Badge, EmptyState } from "../../components/ui";

function riskTone(risk: QueueItem["riskScore"]) {
  return risk === "high" ? "danger" : risk === "medium" ? "warning" : "success";
}

export function QueueTable({
  items,
  emptyTitle,
  emptyDescription,
  now,
}: {
  items: QueueItem[];
  emptyTitle: string;
  emptyDescription: string;
  now: number;
}) {
  if (!items.length) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  return (
    <div className="table-card">
      <div className="table-scroll">
        <table>
          <caption className="sr-only">Danh sách hồ sơ chờ quyết định</caption>
          <thead>
            <tr>
              <th scope="col">Mã hồ sơ</th>
              <th scope="col">Khách hàng</th>
              <th scope="col">Kết luận điều tra</th>
              <th scope="col" className="align-right">
                Số tiền
              </th>
              <th scope="col">Rủi ro</th>
              <th scope="col">Cấp duyệt</th>
              <th scope="col">Hạn xử lý</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">
                <span className="sr-only">Hành động</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const sla = formatCountdown(item.slaDeadline, now);
              return (
                <tr key={item.proposalId} className={item.canApprove ? undefined : "row-restricted"}>
                  <td data-label="Mã hồ sơ">
                    <strong>{item.proposalId}</strong>
                    <small>{item.ticketId}</small>
                  </td>
                  <td data-label="Khách hàng">{item.customerId ?? "—"}</td>
                  <td data-label="Kết luận điều tra">
                    <span className="cell-primary">
                      {item.classification
                        ? (CLASSIFICATION_LABEL[item.classification] ?? item.classification)
                        : "Chưa phân loại"}
                    </span>
                    <small>
                      {item.category ? (CATEGORY_LABEL[item.category] ?? item.category) : "—"}
                    </small>
                  </td>
                  <td data-label="Số tiền" className="align-right amount-cell">{formatMoney(item.amount)}</td>
                  <td data-label="Rủi ro">
                    <Badge tone={riskTone(item.riskScore)}>{RISK_LABEL[item.riskScore]}</Badge>
                  </td>
                  <td data-label="Cấp duyệt">
                    <strong>{item.recommendedTier}</strong>
                  </td>
                  <td data-label="Hạn xử lý" className={sla.overdue ? "sla-overdue" : sla.urgent ? "sla-urgent" : undefined}>
                    {sla.label}
                  </td>
                  <td data-label="Trạng thái">
                    <Badge tone={item.canApprove ? "info" : "neutral"}>
                      {item.canApprove
                        ? PROPOSAL_STATUS_LABEL[item.status]
                        : "Ngoài thẩm quyền của bạn"}
                    </Badge>
                  </td>
                  <td data-label="Hành động">
                    <AppLink
                      className={item.canApprove ? "button button-primary" : "button button-secondary"}
                      href={`/nhan-vien/ho-so/${item.proposalId}`}
                    >
                      {item.canApprove ? "Mở hồ sơ" : "Xem"}
                    </AppLink>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

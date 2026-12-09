"use client";

import { AppLink } from "../../components/AppLink";
import {
  CATEGORY_LABEL,
  CLASSIFICATION_LABEL,
  formatCountdown,
  formatDateTime,
  formatMoney,
  staffStateLabel,
  stateTone,
} from "../../../lib/format";
import type { ComplaintListItem } from "../../../types";
import { Badge, EmptyState } from "../../components/ui";

/**
 * Bảng khiếu nại phía nhân viên.
 *
 * Đi từ ticket chứ không từ proposal, nên hiển thị được cả những ca không bao
 * giờ sinh đề xuất hoàn tiền — nhóm trước đây không xuất hiện ở màn hình nào.
 */
export function ComplaintTable({
  items,
  now,
  emptyTitle,
  emptyDescription,
}: {
  items: ComplaintListItem[];
  now: number;
  emptyTitle: string;
  emptyDescription: string;
}) {
  if (!items.length) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  return (
    <div className="table-card">
      <div className="table-scroll">
        <table>
          <caption className="sr-only">Danh sách khiếu nại</caption>
          <thead>
            <tr>
              <th scope="col">Mã yêu cầu</th>
              <th scope="col">Khách hàng</th>
              <th scope="col">Loại · kết luận</th>
              <th scope="col" className="align-right">
                Số tiền
              </th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Hạn xử lý</th>
              <th scope="col">Cập nhật</th>
              <th scope="col">
                <span className="sr-only">Hành động</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const sla = formatCountdown(item.slaDeadline, now);
              // Ca có đề xuất mở thẳng hồ sơ quyết định; ca không có mở trang chi tiết ticket.
              const href = item.proposalId
                ? `/nhan-vien/ho-so/${item.proposalId}`
                : `/nhan-vien/khieu-nai/${item.ticketId}`;
              return (
                <tr key={item.ticketId}>
                  <td>
                    <strong>{item.ticketId}</strong>
                    {item.txId ? <small>{item.txId}</small> : null}
                  </td>
                  <td>
                    <span className="cell-primary">{item.customerName ?? item.customerId}</span>
                    <small>{item.customerPhone ?? item.customerId}</small>
                  </td>
                  <td>
                    <span className="cell-primary">
                      {item.category ? (CATEGORY_LABEL[item.category] ?? item.category) : "—"}
                    </span>
                    <small>
                      {item.classification
                        ? (CLASSIFICATION_LABEL[item.classification] ?? item.classification)
                        : "Chưa phân loại"}
                    </small>
                  </td>
                  <td className="align-right amount-cell">
                    {item.amount !== null ? formatMoney(item.amount) : "—"}
                  </td>
                  <td>
                    <Badge tone={stateTone(item.state)}>{staffStateLabel(item.state)}</Badge>
                  </td>
                  <td className={sla.overdue ? "sla-overdue" : sla.urgent ? "sla-urgent" : undefined}>
                    {item.slaDeadline ? sla.label : "—"}
                  </td>
                  <td>{formatDateTime(item.updatedAt)}</td>
                  <td>
                    <AppLink className="button button-secondary" href={href}>
                      Mở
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

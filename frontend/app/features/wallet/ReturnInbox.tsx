"use client";

import { useCallback, useEffect, useState } from "react";
import { decideReturn, getReturns, type WalletReturn } from "../../../lib/api";
import { formatDateTime, formatMoney } from "../../../lib/format";
import { useAsyncData } from "../../../lib/hooks";
import { customerSession } from "../../../lib/session";
import { Alert, Button } from "../../components/ui";

const outcomes: Record<string, string> = {
  RETURN_COMPLETED: "Đã hoàn trả về ví người gửi",
  RECIPIENT_REJECTED: "Bạn đã từ chối",
  RECIPIENT_TIMEOUT: "Đã hết hạn phản hồi",
  RETURN_FAILED: "Chưa chuyển tiền. Chuyên viên đang đối chiếu.",
  CLOSED: "Đã đóng hồ sơ",
};

function ReturnItem({ item, refresh }: { item: WalletReturn; refresh: () => void }) {
  const [mode, setMode] = useState<"accept" | "reject" | null>(null);
  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const state = item.state === "AWAITING_RECIPIENT" ? result || item.state : item.state;

  async function submit() {
    const session = customerSession.read();
    if (!session || !mode || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await decideReturn(session.sessionToken, item.ticket_id, mode, mode === "accept" ? otp : undefined);
      setResult(response.state);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không thể gửi phản hồi.");
    } finally {
      setBusy(false);
      setOtp("");
    }
  }

  return (
    <article className="tracking-card">
      <div className="tracking-card-header">
        <div>
          <strong>{formatMoney(item.amount)}</strong>
          <small>Giao dịch {item.tx_id} · {formatDateTime(item.transferred_at)}</small>
        </div>
      </div>
      {state === "AWAITING_RECIPIENT" && item.deadline ? (
        <>
          <p>{item.reminded ? "Nhắc bạn phản hồi. " : ""}Người gửi báo chuyển nhầm. Vui lòng đối chiếu khoản đã nhận trước {formatDateTime(item.deadline)}.</p>
          {mode === null ? (
            <div className="hero-actions">
              <Button onClick={() => setMode("accept")}>Đồng ý hoàn trả</Button>
              <Button variant="secondary" onClick={() => setMode("reject")}>Từ chối</Button>
            </div>
          ) : (
            <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
              {mode === "accept" ? (
                <>
                  <p>Bạn xác nhận trừ {formatMoney(item.amount)} từ ví này để trả về đúng ví người gửi? Nếu đã trả riêng, hãy hủy và liên hệ hỗ trợ.</p>
                  <label>Mã OTP xác nhận
                    <input required autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6}
                      value={otp} onChange={(e) => setOtp(e.target.value)} />
                  </label>
                </>
              ) : <p>Từ chối sẽ kết thúc yêu cầu và giữ nguyên số dư của bạn.</p>}
              {error && <Alert>{error}</Alert>}
              <div className="hero-actions">
                <Button type="submit" loading={busy}>{mode === "accept" ? "Xác nhận hoàn trả" : "Xác nhận từ chối"}</Button>
                <Button type="button" variant="ghost" disabled={busy} onClick={() => { setMode(null); setOtp(""); setError(""); }}>Hủy</Button>
              </div>
            </form>
          )}
        </>
      ) : <p role="status">{outcomes[state] ?? "Đang được xem xét"}</p>}
    </article>
  );
}

export function ReturnInbox({ refresh }: { refresh: () => void }) {
  const load = useCallback(async () => {
    const session = customerSession.read();
    return session ? getReturns(session.sessionToken) : [];
  }, []);
  const { data, error, reload } = useAsyncData(load);
  useEffect(() => {
    const timer = window.setInterval(() => void reload(), 30000);
    return () => window.clearInterval(timer);
  }, [reload]);

  if (error) return <Alert>Chưa tải được yêu cầu hoàn trả. <button onClick={() => void reload()}>Thử lại</button></Alert>;
  if (!data?.length) return null;
  return (
    <section className="section-block">
      <h2>Yêu cầu hoàn trả</h2>
      {data.map(item => <ReturnItem key={item.ticket_id} item={item} refresh={() => { refresh(); void reload(); }} />)}
    </section>
  );
}

"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { AppLink } from "../../components/AppLink";
import { CustomerShell } from "../../components/CustomerShell";
import { Alert, Button, Field } from "../../components/ui";
import { createTransfer } from "../../../lib/api";
import { customerSession } from "../../../lib/session";
import { formatMoney } from "../../../lib/format";
import { ScenarioPanel } from "../../features/wallet/ScenarioPanel";

const demoEnabled = process.env.NEXT_PUBLIC_ENABLE_FAULT_INJECTION === "true";

/** Ví/đối tác liên kết — đích P2P ngoài hệ nhưng không phải nạp/rút ngân hàng. */
const LINKED_WALLETS = [
  { value: "vi_momo", label: "Ví MoMo" },
  { value: "vi_zalopay", label: "Ví ZaloPay" },
  { value: "vi_viettelmoney", label: "Viettel Money" },
];

type Destination = "internal" | "linked";

export default function TransferPage() {
  const router = useRouter();
  const [destination, setDestination] = useState<Destination>("internal");
  const [recipient, setRecipient] = useState("");
  const [linkedWallet, setLinkedWallet] = useState(LINKED_WALLETS[0].value);
  const [amount, setAmount] = useState("");
  const [scenario, setScenario] = useState("normal");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const value = Number(amount);
  const ready = value > 0 && (destination === "linked" || recipient.trim().length > 0);

  async function submit() {
    const session = customerSession.read();
    if (!session) {
      router.push("/xac-thuc");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await createTransfer(
        {
          idempotencyKey: crypto.randomUUID(),
          // Backend nhận `linked_wallet` làm đích ví liên kết. Khách chọn từ
          // danh sách chứ không phải gõ tay đúng chuỗi đó.
          recipient: destination === "linked" ? "linked_wallet" : recipient.trim(),
          amount: value,
          ...(demoEnabled && scenario !== "normal" ? { scenario } : {}),
        },
        session.sessionToken,
      );
      router.push("/vi");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chuyển tiền.");
      setBusy(false);
    }
  }

  return (
    <CustomerShell>
      <div className="page page-narrow">
        <div className="page-heading">
          <div>
            <AppLink className="back-link" href="/vi">
              ← Về Ví của tôi
            </AppLink>
            <span className="eyebrow">Chuyển tiền</span>
            <h1>Chuyển tiền giữa các ví</h1>
            <p>Chuyển tới ví trong hệ thống, hoặc sang một ví liên kết bên ngoài.</p>
          </div>
        </div>

        {demoEnabled ? <ScenarioPanel value={scenario} onChange={(next) => {
          setScenario(next);
          if (next === "partner_success") setDestination("linked");
        }} /> : null}

        <div className="form-card">
          <Field label="Chuyển tới" required>
            <select
              value={destination}
              onChange={(event) => {
                setDestination(event.target.value as Destination);
                if (scenario === "partner_success") setScenario("normal");
              }}
            >
              <option value="internal">Ví trong hệ thống (theo số điện thoại)</option>
              <option value="linked">Ví liên kết bên ngoài</option>
            </select>
          </Field>

          {destination === "internal" ? (
            <Field label="Số điện thoại người nhận" required hint="Ví dụ: 0907654321">
              <input
                value={recipient}
                onChange={(event) => setRecipient(event.target.value)}
                placeholder="0907654321"
                inputMode="tel"
                autoComplete="off"
              />
            </Field>
          ) : (
            <Field
              label="Nhà cung cấp ví"
              required
              hint="Lệnh sang ví liên kết ở trạng thái đang xử lý cho tới khi đối tác phản hồi."
            >
              <select value={linkedWallet} onChange={(event) => setLinkedWallet(event.target.value)}>
                {LINKED_WALLETS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </Field>
          )}

          <Field label="Số tiền" required hint={value > 0 ? formatMoney(value) : "Đơn vị: đồng"}>
            <input
              inputMode="numeric"
              value={amount}
              onChange={(event) => setAmount(event.target.value.replace(/[^\d]/g, ""))}
              placeholder="100000"
            />
          </Field>

          {error ? <Alert>{error}</Alert> : null}

          <div className="form-actions">
            <Button variant="ghost" onClick={() => router.push("/vi")}>
              Hủy
            </Button>
            <Button onClick={submit} loading={busy} disabled={!ready}>
              Xác nhận chuyển
            </Button>
          </div>
        </div>
      </div>
    </CustomerShell>
  );
}

"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { AppLink } from "../../components/AppLink";
import { CustomerShell } from "../../components/CustomerShell";
import { Alert, Button, Field } from "../../components/ui";
import { createPayment } from "../../../lib/api";
import { customerSession } from "../../../lib/session";
import { formatMoney } from "../../../lib/format";
import { ScenarioPanel } from "../../features/wallet/ScenarioPanel";

const demoEnabled = process.env.NEXT_PUBLIC_ENABLE_FAULT_INJECTION === "true";

const MERCHANTS = [
  { value: "m_772", label: "Học phí · hóa đơn dịch vụ", hint: "Đối soát nội bộ" },
  { value: "m_ext_01", label: "Đơn vị bán hàng bên thứ ba", hint: "Đối soát qua đối tác" },
];

export default function PaymentPage() {
  const router = useRouter();
  const [merchantId, setMerchantId] = useState(MERCHANTS[0].value);
  const [reference, setReference] = useState("");
  const [amount, setAmount] = useState("");
  const [scenario, setScenario] = useState("normal");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const value = Number(amount);
  const selected = MERCHANTS.find((item) => item.value === merchantId);

  async function submit() {
    const session = customerSession.read();
    if (!session) {
      router.push("/xac-thuc");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await createPayment(
        {
          idempotencyKey: crypto.randomUUID(),
          merchantId,
          referenceCode: reference.trim(),
          amount: value,
          ...(demoEnabled && scenario !== "normal" ? { scenario } : {}),
        },
        session.sessionToken,
      );
      router.push("/vi");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thanh toán.");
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
            <span className="eyebrow">Thanh toán</span>
            <h1>Thanh toán đơn vị bán hàng</h1>
            <p>
              Loại đơn vị bán hàng ở đây là <strong>dữ liệu hệ thống</strong>. Nó khác với loại dịch vụ bạn
              tự khai khi gửi khiếu nại — hai nguồn khác nhau, không thay thế cho nhau.
            </p>
          </div>
        </div>

        {demoEnabled ? <ScenarioPanel payment value={scenario} onChange={setScenario} /> : null}

        <div className="form-card">
          <Field label="Đơn vị thụ hưởng" required hint={selected?.hint}>
            <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)}>
              {MERCHANTS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </Field>

          <Field
            label="Mã đơn hàng"
            required
            hint="Hai lần thanh toán cùng mã đơn trong 10 phút được coi là trùng lặp."
          >
            <input
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              placeholder="DH-1001"
              autoComplete="off"
            />
          </Field>

          <Field label="Số tiền" required hint={value > 0 ? formatMoney(value) : "Đơn vị: đồng"}>
            <input
              inputMode="numeric"
              value={amount}
              onChange={(event) => setAmount(event.target.value.replace(/[^\d]/g, ""))}
              placeholder="600000"
            />
          </Field>

          {error ? <Alert>{error}</Alert> : null}

          <div className="form-actions">
            <Button variant="ghost" onClick={() => router.push("/vi")}>
              Hủy
            </Button>
            <Button onClick={submit} loading={busy} disabled={!reference.trim() || value <= 0}>
              Xác nhận thanh toán
            </Button>
          </div>
        </div>
      </div>
    </CustomerShell>
  );
}

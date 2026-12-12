"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { verifyOtp } from "../../lib/api";
import { customerSession } from "../../lib/session";
import { AppLink } from "../components/AppLink";
import { CustomerShell } from "../components/CustomerShell";
import { useToast } from "../components/Toast";
import { Alert, Button, Field } from "../components/ui";

const OTP_LENGTH = 6;
const RESEND_SECONDS = 120;

// Bản triển khai demo bật cờ này để hiển thị tài khoản dùng thử. Ở môi trường
// thật cờ tắt và màn hình không lộ bất kỳ thông tin đăng nhập nào.
const SHOW_DEMO_HINTS = process.env.NEXT_PUBLIC_DEMO_HINTS === "true";

export default function VerifyPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const toast = useToast();
  // Đăng nhập từ header/trang chủ không có `next`, nên phải quay về trang chủ;
  // chỉ các trang cần xác thực mới truyền đích tiếp tục cụ thể.
  const nextPath = searchParams.get("next") || "/";

  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(RESEND_SECONDS);

  useEffect(() => {
    if (customerSession.read()) router.replace(nextPath);
  }, [nextPath, router]);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = window.setTimeout(() => setSecondsLeft((value) => value - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [secondsLeft]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");

    if (!/^0\d{8,10}$/.test(phone)) {
      setError("Số điện thoại chưa đúng định dạng.");
      return;
    }
    if (otp.length !== OTP_LENGTH) {
      setError(`Mã xác thực gồm ${OTP_LENGTH} chữ số.`);
      return;
    }

    setSubmitting(true);
    try {
      const session = await verifyOtp(phone, otp);
      customerSession.write(session);
      toast.success("Xác thực thành công.");
      router.push(nextPath);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không xác thực được.");
    } finally {
      setSubmitting(false);
    }
  }

  const countdown = `${String(Math.floor(secondsLeft / 60)).padStart(2, "0")}:${String(
    secondsLeft % 60,
  ).padStart(2, "0")}`;

  return (
    <CustomerShell>
      <div className="page page-narrow">
        <div className="page-heading">
          <div>
            <AppLink className="back-link" href="/">
              ← Về trang chủ
            </AppLink>
            <span className="eyebrow">Xác thực tài khoản</span>
            <h1>Đăng nhập vào ResolvePay</h1>
            <p>
              Xác thực giúp hệ thống chỉ hiển thị giao dịch, ví và khiếu nại thuộc đúng tài khoản của bạn.
            </p>
          </div>
        </div>

        <form className="auth-card" onSubmit={submit} noValidate>
          <Field label="Số điện thoại" required hint="Số điện thoại đã đăng ký ví ResolvePay">
            <input
              type="tel"
              inputMode="numeric"
              autoComplete="tel"
              value={phone}
              onChange={(event) => setPhone(event.target.value.replace(/\D/g, ""))}
              placeholder="0901234567"
            />
          </Field>

          <Field label={`Mã xác thực ${OTP_LENGTH} chữ số`} required>
            <input
              className="otp-input"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={OTP_LENGTH}
              value={otp}
              onChange={(event) => setOtp(event.target.value.replace(/\D/g, ""))}
              placeholder="000000"
            />
          </Field>

          {error ? <Alert>{error}</Alert> : null}

          <Button type="submit" loading={submitting}>
            Xác thực và tiếp tục
          </Button>

          <p className="auth-meta">
            {secondsLeft > 0 ? `Gửi lại mã sau ${countdown}` : "Bạn có thể yêu cầu gửi lại mã."}
          </p>
        </form>

        {SHOW_DEMO_HINTS ? (
          <aside className="demo-hint">
            <strong>Tài khoản dùng thử</strong>
            <p>
              Số điện thoại <code>0901234567</code> · mã xác thực <code>482910</code>
            </p>
            <Button
              variant="ghost"
              type="button"
              onClick={() => {
                setPhone("0901234567");
                setOtp("482910");
              }}
            >
              Điền sẵn tài khoản dùng thử
            </Button>
            <Button variant="ghost" type="button" onClick={() => {
              setPhone("0907654321");
              setOtp("482910");
            }}>
              Dùng ví người nhận · 0907654321
            </Button>
          </aside>
        ) : null}
      </div>
    </CustomerShell>
  );
}

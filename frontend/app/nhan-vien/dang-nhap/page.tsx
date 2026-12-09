"use client";

import { AppLink } from "../../components/AppLink";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { staffLogin } from "../../../lib/api";
import { staffSession } from "../../../lib/session";
import { BackendIndicator, useBackendState } from "../../components/BackendStatus";
import { useToast } from "../../components/Toast";
import { Alert, Button, Field } from "../../components/ui";

const SHOW_DEMO_HINTS = process.env.NEXT_PUBLIC_DEMO_HINTS === "true";

export default function StaffLoginPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const toast = useToast();
  const backendState = useBackendState();
  const nextPath = searchParams.get("next") || "/nhan-vien";

  const [approverId, setApproverId] = useState("");
  const [passcode, setPasscode] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (staffSession.read()) router.replace(nextPath);
  }, [nextPath, router]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (!approverId.trim() || !passcode) {
      setError("Vui lòng nhập mã nhân viên và mật khẩu.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await staffLogin(approverId.trim(), passcode);
      staffSession.write(session);
      toast.success(`Xin chào ${session.fullName}.`);
      router.push(nextPath);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không đăng nhập được.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="portal portal-staff staff-login-shell">
      <main id="main" className="staff-login-main">
        <div className="staff-login-card">
          <div className="brand">
            <span className="brand-mark brand-mark-staff" aria-hidden="true">
              VP
            </span>
            <span>
              <strong>Cổng kiểm soát</strong>
              <small>Phê duyệt hoàn tiền · luôn có người duyệt</small>
            </span>
          </div>

          <h1>Đăng nhập nhân viên</h1>
          <p>
            Khu vực dành cho chuyên viên kiểm soát. Mọi quyết định phê duyệt đều được ghi vào nhật ký
            truy vết cùng danh tính người thao tác.
          </p>

          <form onSubmit={submit} noValidate>
            <Field label="Mã nhân viên" required>
              <input
                value={approverId}
                onChange={(event) => setApproverId(event.target.value)}
                placeholder="nv_103"
                autoComplete="username"
              />
            </Field>
            <Field label="Mật khẩu cổng kiểm soát" required>
              <input
                type="password"
                value={passcode}
                onChange={(event) => setPasscode(event.target.value)}
                autoComplete="current-password"
              />
            </Field>

            {error ? <Alert>{error}</Alert> : null}

            <Button type="submit" loading={submitting}>
              Đăng nhập
            </Button>
          </form>

          {SHOW_DEMO_HINTS ? (
            <aside className="demo-hint">
              <strong>Tài khoản dùng thử</strong>
              <p>Hai trục quyền tách rời — không suy ra được trục này từ trục kia.</p>

              <div className="demo-hint-lane demo-hint-lane-money">
                <span className="demo-hint-lane-label">Duyệt hoàn tiền</span>
                <div className="demo-hint-chips">
                  <span><code>nv_101</code> L1</span>
                  <span><code>nv_102</code> L2</span>
                  <span><code>nv_103</code> L3</span>
                  <span><code>nv_104</code> L4</span>
                  <span><code>nv_sec</code> an ninh</span>
                </div>
              </div>

              <div className="demo-hint-lane demo-hint-lane-rule">
                <span className="demo-hint-lane-label">Sửa quy trình</span>
                <div className="demo-hint-chips">
                  <span><code>nv_wfadmin</code> quản trị</span>
                  <span><code>nv_editor</code> soạn thảo</span>
                </div>
              </div>

              <p>
                <code>nv_104</code> ký kích hoạt được nhưng không soạn được quy tắc, còn{" "}
                <code>nv_editor</code> soạn được nhưng không tự kích hoạt. Chạy trọn vòng sửa quy trình
                cần cả hai người.
              </p>
              <p>
                Mật khẩu mặc định: <code>resolvepay-demo</code>
              </p>
            </aside>
          ) : null}

          <div className="staff-login-footer">
            <BackendIndicator state={backendState} />
            <AppLink href="/">Cổng khách hàng</AppLink>
          </div>
        </div>
      </main>
    </div>
  );
}

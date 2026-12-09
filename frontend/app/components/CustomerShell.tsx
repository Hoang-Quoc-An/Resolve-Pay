"use client";

import { AppLink } from "./AppLink";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { useCustomerSession } from "../../lib/hooks";
import { customerSession } from "../../lib/session";
import { BackendIndicator, useBackendState } from "./BackendStatus";

const NAV = [
  { href: "/", label: "Trang chủ" },
  { href: "/vi", label: "Ví của tôi" },
  { href: "/khieu-nai", label: "Gửi khiếu nại" },
  { href: "/theo-doi", label: "Tra cứu khiếu nại" },
  { href: "/tro-ly", label: "Trợ lý AI & Hỏi đáp" },
];

function maskPhone(phone: string): string {
  return phone.length > 6 ? `${phone.slice(0, 4)}•••${phone.slice(-3)}` : phone;
}

export function CustomerShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const backendState = useBackendState();
  const session = useCustomerSession();
  const [menuOpen, setMenuOpen] = useState(false);
  const isChatPage = pathname === "/tro-ly" || pathname === "/chat" || pathname === "/khieu-nai/chat";

  function signOut() {
    customerSession.clear();
    router.push("/");
  }

  return (
    <div className="portal portal-customer">
      <a className="skip-link" href="#main">
        Bỏ qua điều hướng
      </a>

      <header className="portal-header">
        <nav className="portal-switch" aria-label="Chuyển cổng">
          <AppLink className="active" href="/" aria-current="page">
            Cổng khách hàng
          </AppLink>
          <AppLink href="/nhan-vien/dang-nhap">Cổng nhân viên</AppLink>
        </nav>

        <button
          type="button"
          className="menu-button"
          aria-label="Mở điều hướng"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          ☰
        </button>

        <nav className={menuOpen ? "portal-nav open" : "portal-nav"} aria-label="Điều hướng khách hàng">
          {NAV.map((item) => {
            const active = item.href === "/tro-ly" ? isChatPage : pathname === item.href;
            return (
              <AppLink
                key={item.href}
                href={item.href}
                className={active ? "active" : ""}
                aria-current={active ? "page" : undefined}
                onClick={() => setMenuOpen(false)}
              >
                {item.label}
              </AppLink>
            );
          })}
        </nav>

        <div className="portal-header-actions">
          {session ? (
            <div className="account-chip">
              <span className="account-avatar" aria-hidden="true">
                {session.phoneNumber.slice(-2)}
              </span>
              <span>
                <strong>{session.fullName || maskPhone(session.phoneNumber)}</strong>
                <button type="button" className="text-button" onClick={signOut}>
                  Đăng xuất
                </button>
              </span>
            </div>
          ) : (
            <AppLink className="button button-secondary" href="/xac-thuc">
              Đăng nhập
            </AppLink>
          )}
        </div>
      </header>

      <main id="main" className={isChatPage ? "portal-main portal-main-chat" : "portal-main"}>
        {children}
      </main>

      <footer className="portal-footer">
        <div>
          <strong>ResolvePay · Trung tâm xử lý khiếu nại giao dịch</strong>
          <p>
            Điều tra được thực hiện tự động trên dữ liệu hệ thống. Mọi quyết định hoàn tiền đều do
            chuyên viên kiểm soát phê duyệt.
          </p>
        </div>
        <BackendIndicator state={backendState} />
      </footer>
    </div>
  );
}

"use client";

import { AppLink } from "./AppLink";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useHydrated, useStaffSession } from "../../lib/hooks";
import { staffSession } from "../../lib/session";
import type { StaffSession } from "../../types";
import { DRY_RUN_ENABLED } from "../features/investigation";
import { BackendIndicator, useBackendState } from "./BackendStatus";
import { Skeleton } from "./ui";

/** Vai nào thấy được khu vực quy trình. Gương của `WORKFLOW_PERMISSIONS` trong
 *  `src/middleware/rbac.py` — trục quyền này tách hẳn khỏi thang duyệt tiền
 *  (ADR-006), nên không suy ra được từ `roleLevel`. */
const WORKFLOW_ROLES = new Set(["workflow_admin", "workflow_editor", "staff_l4", "staff_l3", "security_officer"]);

function navFor(role: string) {
  return [
    { href: "/nhan-vien", label: "Hàng chờ phê duyệt", icon: "≡" },
    { href: "/nhan-vien/khieu-nai", label: "Tất cả khiếu nại", icon: "☰" },
    { href: "/nhan-vien/xem-xet-thu-cong", label: "Xem xét thủ công", icon: "⚑" },
    { href: "/nhan-vien/chinh-sach", label: "Tra cứu chính sách", icon: "⌕" },
    // Vai không có quyền workflow bấm vào chỉ nhận 403; giấu đi thay vì dẫn
    // người ta tới ngõ cụt.
    ...(WORKFLOW_ROLES.has(role)
      ? [
          { href: "/nhan-vien/workflow", label: "Quản lý quy trình", icon: "⚙" },
          { href: "/nhan-vien/workflow/bang-quyet-dinh", label: "Bảng quyết định", icon: "⊞" },
        ]
      : []),
    { href: "/nhan-vien/audit", label: "Nhật ký truy vết", icon: "↺" },
    // S10 là điểm vào nội bộ; chỉ xuất hiện khi cờ được bật có chủ đích.
    ...(DRY_RUN_ENABLED
      ? [{ href: "/nhan-vien/chay-thu", label: "Chạy thử điều tra", icon: "⌁" }]
      : []),
  ];
}

/**
 * Khung cổng nhân viên. Mọi trang bên trong đều yêu cầu phiên đăng nhập; chưa
 * có phiên thì chuyển thẳng về màn đăng nhập kèm đường dẫn quay lại.
 */
export function StaffShell({
  children,
}: {
  children: (session: StaffSession) => ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const backendState = useBackendState();
  const session = useStaffSession();
  const hydrated = useHydrated();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (hydrated && !session) {
      router.replace(`/nhan-vien/dang-nhap?next=${encodeURIComponent(pathname)}`);
    }
  }, [hydrated, pathname, router, session]);

  function signOut() {
    staffSession.clear();
    router.replace("/nhan-vien/dang-nhap");
  }

  if (!session) {
    return (
      <div className="portal portal-staff">
        <main className="portal-main">
          <div className="page">
            <Skeleton lines={6} />
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="portal portal-staff">
      <a className="skip-link" href="#main">
        Bỏ qua điều hướng
      </a>

      <header className="portal-header staff-header">
        <div className="brand-cluster">
          <button
            type="button"
            className="menu-button"
            aria-label="Mở điều hướng"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            ☰
          </button>
          <nav className="portal-switch" aria-label="Chuyển cổng">
            <AppLink href="/">Cổng khách hàng</AppLink>
            <AppLink className="active" href="/nhan-vien" aria-current="page">
              Cổng nhân viên
            </AppLink>
          </nav>
        </div>

        <div className="portal-header-actions">
          <div className="account-chip">
            <span className="account-avatar" aria-hidden="true">
              {session.tier}
            </span>
            <span>
              <strong>{session.fullName}</strong>
              <button type="button" className="text-button" onClick={signOut}>
                Đăng xuất
              </button>
            </span>
          </div>
        </div>
      </header>

      <aside className={menuOpen ? "staff-sidebar open" : "staff-sidebar"}>
        <nav aria-label="Điều hướng nhân viên">
          {navFor(session.role).map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <AppLink
                key={item.href}
                href={item.href}
                className={active ? "nav-item active" : "nav-item"}
                aria-current={active ? "page" : undefined}
                onClick={() => setMenuOpen(false)}
              >
                <span className="icon" aria-hidden="true">
                  {item.icon}
                </span>
                <span>{item.label}</span>
              </AppLink>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          <BackendIndicator state={backendState} />
        </div>
      </aside>

      {menuOpen ? (
        <button className="sidebar-scrim" aria-label="Đóng điều hướng" onClick={() => setMenuOpen(false)} />
      ) : null}

      <main id="main" className="portal-main staff-main">
        {children(session)}
      </main>
    </div>
  );
}

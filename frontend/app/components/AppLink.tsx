"use client";

import { useRouter } from "next/navigation";
import type { AnchorHTMLAttributes, MouseEvent, ReactNode } from "react";

/**
 * Liên kết điều hướng nội bộ.
 *
 * Thay cho `next/link` vì shim của vinext hỏng ở bản build production: khi bấm,
 * `navigateClientSide` trong bundle client là `undefined` và ném
 * `TypeError: e is not a function`, làm mọi liên kết mất tác dụng. Lỗi chỉ xuất
 * hiện sau khi build (dev chạy bình thường) và còn nguyên ở vinext 1.0.0-beta.5.
 *
 * `useRouter().push()` đi theo đường khác và hoạt động đúng ở cả dev lẫn
 * production, nên component này dựng thẻ `<a>` thật rồi tự điều hướng bằng
 * router. Giữ thẻ `<a href>` để chuột giữa, Cmd/Ctrl-click, "mở tab mới" và
 * trình đọc màn hình vẫn hoạt động như liên kết bình thường.
 */
export function AppLink({
  href,
  children,
  onClick,
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; children: ReactNode }) {
  const router = useRouter();

  function handleClick(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event);

    // Nhường lại cho trình duyệt ở mọi trường hợp người dùng chủ đích mở khác đi.
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      (event.currentTarget.target && event.currentTarget.target !== "_self")
    ) {
      return;
    }

    event.preventDefault();
    router.push(href);
  }

  return (
    <a href={href} onClick={handleClick} {...props}>
      {children}
    </a>
  );
}

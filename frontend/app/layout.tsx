import type { Metadata, Viewport } from "next";
import "./globals.css";
import { ToastProvider } from "./components/Toast";

export const metadata: Metadata = {
  title: "ResolvePay · Trung tâm xử lý khiếu nại giao dịch",
  description:
    "Gửi và theo dõi khiếu nại giao dịch ví điện tử ResolvePay. Điều tra tự động trên dữ liệu hệ thống, mọi khoản hoàn tiền do chuyên viên kiểm soát phê duyệt.",
  icons: { icon: "/favicon.svg", shortcut: "/favicon.svg" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#006b68",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi">
      <body>
        <ToastProvider>{children}</ToastProvider>
      </body>
    </html>
  );
}

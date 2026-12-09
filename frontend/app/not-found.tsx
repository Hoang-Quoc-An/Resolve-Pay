import { AppLink } from "./components/AppLink";

export default function NotFound() {
  return (
    <div className="portal">
      <main className="portal-main">
        <div className="page page-narrow status-page">
          <span className="eyebrow">Lỗi 404</span>
          <h1>Không tìm thấy trang này</h1>
          <p>
            Đường dẫn bạn mở không tồn tại hoặc đã được thay đổi. Bạn có thể quay lại trang chủ hoặc
            tra cứu yêu cầu bằng mã khiếu nại.
          </p>
          <div className="hero-actions">
            <AppLink className="button button-primary" href="/">
              Về trang chủ
            </AppLink>
            <AppLink className="button button-secondary" href="/theo-doi">
              Tra cứu khiếu nại
            </AppLink>
          </div>
        </div>
      </main>
    </div>
  );
}

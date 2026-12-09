import { AppLink } from "./components/AppLink";
import { CustomerShell } from "./components/CustomerShell";

const STEPS = [
  {
    title: "Gửi yêu cầu",
    detail: "Chọn giao dịch và lý do khiếu nại. Không cần mô tả dài, không cần gọi tổng đài.",
  },
  {
    title: "Hệ thống tra cứu",
    detail: "Giao dịch được đối chiếu tự động trên dữ liệu hệ thống trong vòng vài giây.",
  },
  {
    title: "Chuyên viên phê duyệt",
    detail: "Mọi khoản hoàn tiền đều do chuyên viên kiểm soát quyết định, không tự động chi trả.",
  },
  {
    title: "Theo dõi kết quả",
    detail: "Bạn xem được từng bước đã hoàn tất và căn cứ quy định áp dụng cho yêu cầu.",
  },
];

const CATEGORIES = [
  { title: "Chuyển nhầm", detail: "Tiền đã chuyển tới sai người nhận." },
  { title: "Tiền chưa về", detail: "Tài khoản bị trừ nhưng bên nhận chưa nhận được." },
  { title: "Trừ tiền hai lần", detail: "Cùng một đơn hàng bị ghi nợ lặp." },
  { title: "Hoàn tiền dịch vụ", detail: "Dịch vụ lỗi hoặc chưa được cung cấp." },
];

export default function HomePage() {
  return (
    <CustomerShell>
      <div className="page page-home">
        <section className="hero">
          <div className="hero-copy">
            <span className="eyebrow">Khiếu nại giao dịch</span>
            <h1>Xử lý khiếu nại giao dịch, không phải chờ tổng đài.</h1>
            <p>
              Gửi yêu cầu trực tiếp trong ứng dụng. Hệ thống tra cứu giao dịch của bạn ngay lập tức và
              chuyển hồ sơ tới đúng cấp chuyên viên có thẩm quyền quyết định.
            </p>
            <div className="hero-actions">
              <AppLink className="button button-primary" href="/khieu-nai">
                Gửi khiếu nại
              </AppLink>
              <AppLink className="button button-secondary" href="/theo-doi">
                Tra cứu yêu cầu đã gửi
              </AppLink>
            </div>
          </div>

          <aside className="hero-panel" aria-label="Cam kết xử lý">
            <h2>Cam kết xử lý</h2>
            <dl>
              <div>
                <dt>Kiểm tra ban đầu</dt>
                <dd>Thường hoàn tất trong vài giây; một số trường hợp cần đối soát thêm.</dd>
              </div>
              <div>
                <dt>Quyết định hoàn tiền</dt>
                <dd>100% do chuyên viên phê duyệt, không có chi trả tự động</dd>
              </div>
              <div>
                <dt>Đối soát ngân hàng</dt>
                <dd>Tối đa 30 ngày làm việc theo quy định</dd>
              </div>
            </dl>
          </aside>
        </section>

        <section className="section-block">
          <div className="section-heading">
            <div>
              <span className="eyebrow">Quy trình</span>
              <h2>Bốn bước từ lúc gửi tới lúc có kết quả</h2>
            </div>
          </div>
          <ol className="step-grid">
            {STEPS.map((step, index) => (
              <li className="step-card" key={step.title}>
                <span className="step-number">{index + 1}</span>
                <strong>{step.title}</strong>
                <p>{step.detail}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="section-block">
          <div className="section-heading">
            <div>
              <span className="eyebrow">Phạm vi hỗ trợ</span>
              <h2>Bốn nhóm khiếu nại được tiếp nhận</h2>
            </div>
          </div>
          <div className="category-summary-grid">
            {CATEGORIES.map((item) => (
              <article className="category-summary" key={item.title}>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
              </article>
            ))}
          </div>
          <p className="section-note">
            Giao dịch khiếu nại được trong vòng 60 ngày kể từ ngày phát sinh. Trường hợp ngoài bốn
            nhóm trên sẽ được chuyển chuyên viên xem xét trực tiếp.
          </p>
        </section>
      </div>
    </CustomerShell>
  );
}

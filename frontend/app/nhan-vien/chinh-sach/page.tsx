"use client";

import { FormEvent, useState } from "react";

import { ApiError, getPolicyCitation, searchPolicies, type PolicyCitation, type PolicySearchResult } from "../../../lib/api";
import { StaffShell } from "../../components/StaffShell";
import { useStaffSession } from "../../../lib/hooks";
import { Alert, Button, Card, Field, Skeleton } from "../../components/ui";

export default function PolicyLookupPage() {
  return <StaffShell>{() => <PolicyLookupView />}</StaffShell>;
}

function PolicyLookupView() {
  const session = useStaffSession();
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<PolicySearchResult | null>(null);
  const [citation, setCitation] = useState<PolicyCitation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    setLoading(true);
    setError(null);
    setCitation(null);
    try {
      if (!session) throw new Error("Cần đăng nhập cổng nhân viên.");
      setResult(await searchPolicies(text, session.sessionToken));
    } catch (err) {
      setResult(null);
      setError(err instanceof ApiError ? err.message : "Không thể tra cứu chính sách.");
    } finally {
      setLoading(false);
    }
  }

  async function openCitation(clauseCode: string) {
    setLoading(true);
    setError(null);
    try {
      setCitation(await getPolicyCitation(clauseCode));
    } catch (err) {
      setCitation(null);
      setError(err instanceof ApiError ? err.message : "Không tải được đoạn trích chính sách.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">Chính sách & căn cứ</span>
          <h1>Tra cứu chính sách</h1>
          <p>Tìm nội dung tham khảo; quyết định xử lý vẫn phải dựa trên điều khoản hiệu lực và bằng chứng hồ sơ.</p>
        </div>
      </div>

      <Card title="Tìm trong kho chính sách">
        <form onSubmit={submit} className="policy-search-form">
          <Field label="Câu hỏi hoặc mã điều khoản">
            <input id="policy-query" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ví dụ: thời hạn tra soát ngân hàng" />
          </Field>
          <Button type="submit" variant="primary" loading={loading}>Tra cứu</Button>
        </form>
      </Card>

      {error ? <Alert tone="error">{error}</Alert> : null}
      {loading && !result ? <Skeleton lines={4} /> : null}
      {result ? (
        <Card title="Kết quả tra cứu">
          <p>{result.answer}</p>
          {result.citations.length ? (
            <ul className="evidence-list" aria-label="Các điều khoản liên quan">
              {result.citations.map((item) => (
                <li key={item.clause_code}>
                  <div>
                    <strong>{item.clause_code}</strong>
                    <p className="subtle">{item.citation_customer ?? item.source_ref ?? "Điều khoản liên quan"}</p>
                  </div>
                  <Button type="button" size="sm" variant="secondary" onClick={() => void openCitation(item.clause_code)}>
                    Xem đoạn gốc
                  </Button>
                </li>
              ))}
            </ul>
          ) : <p className="subtle">Không tìm thấy điều khoản phù hợp.</p>}
        </Card>
      ) : null}

      {citation ? (
        <Card title={`Đoạn gốc — ${citation.clause_code}`}>
          <p className="subtle">{citation.source_doc}{citation.page ? ` · trang ${citation.page}` : ""}</p>
          <details className="policy-excerpt" open>
            <summary>Đọc đoạn trích từ tài liệu nguồn</summary>
            <pre>{citation.excerpt}</pre>
          </details>
          <p><strong>Câu chữ gửi khách:</strong> {citation.citation_customer}</p>
        </Card>
      ) : null}
    </div>
  );
}

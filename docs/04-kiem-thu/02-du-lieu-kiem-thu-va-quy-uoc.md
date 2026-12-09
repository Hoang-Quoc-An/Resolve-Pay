# Dữ liệu kiểm thử và quy ước phát triển

## Dữ liệu/corpus

- `data/workflow_versions/`: workflow version và baseline nghiệp vụ.
- `data/policy_docs/`: corpus chính sách nguồn; dùng để kiểm citation/RAG.
- `data/seed_conversations.json`: transcript fixture cho hội thoại.
- Script `build_corpus.py`, `build_nlu_corpus.py`, `build_conversation_fixture.py`: sinh dữ liệu có thể lặp lại; không sửa kết quả sinh trực tiếp nếu có script nguồn.

Sau khi thay policy docs, chạy build vector index trước khi test RAG thủ công. Sau khi thay workflow/corpus, cập nhật fixture/corpus liên quan và review diff cùng test.

## Quy ước thay đổi

1. Thay đổi nghiệp vụ phải đi cùng service/API test; thay đổi UI đi cùng component test khi có guard/nhánh quan trọng.
2. Không kiểm tra quyền hoặc chặn hành vi chỉ ở frontend.
3. Không commit `.env`, DB local, Chroma index sinh cục bộ, coverage hay cache.
4. Khi thay endpoint/field, dùng OpenAPI và test như hợp đồng; cập nhật tài liệu chuyên đề tương ứng.
5. Trước PR, chạy tối thiểu phần lệnh liên quan; trước merge, CI phải xanh.

## Lệnh kiểm tra

```bash
make check
make frontend-check
make smoke
```

Trên Windows, nếu không có môi trường Unix cho `make`, dùng Docker để build/test hoặc chạy các lệnh Python/npm tương ứng theo shell hỗ trợ.

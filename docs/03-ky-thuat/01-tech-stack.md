# Tech stack

**Trạng thái:** phản ánh cấu hình hiện tại

| Lớp | Công nghệ | Ghi chú |
|---|---|---|
| Frontend | React 19, TypeScript, Vinext/Vite, Tailwind CSS | Build sang Cloudflare Workers; test bằng Vitest |
| Backend | Python 3.11+, FastAPI, Pydantic | REST API tại `/api/v1` |
| Orchestration | LangGraph, LangChain | Rule engine là nguồn quyết định; LLM chỉ hỗ trợ các bề mặt cho phép |
| Dữ liệu | SQLAlchemy, SQLite local / PostgreSQL 16 | PostgreSQL là dialect kiểm thêm trong CI |
| Vector retrieval | ChromaDB persistent + BM25 | Index được lưu dưới `data/chroma` mặc định |
| LLM | Mistral `mistral-small-2603` → OpenAI `gpt-5.6-terra` → Gemini `gemini-2.5-flash` | Gọi tuần tự và trả kết quả thành công đầu tiên; cả ba lỗi thì dùng fallback nghiệp vụ |
| Hạ tầng local | Docker Compose | PostgreSQL + backend + frontend |
| Chất lượng | Ruff, mypy, pytest, Vitest, GitHub Actions | CI còn build/serve hai Docker image |

Không dùng pgvector trong code hiện tại. Không cần API embedding riêng: ChromaDB tạo embedding cục bộ lúc build index. Đổi provider/model qua `.env`; không commit API key. Runtime không còn dùng Groq hay `whisper-large-v3-turbo`.

Yêu cầu phát triển không Docker: Python 3.11+ và Node 22+. Trên Windows, dùng Docker hoặc chạy từng lệnh phù hợp shell; script `npm run dev` hiện dùng cú pháp biến môi trường kiểu POSIX nên không phải lệnh phát triển native Windows được hỗ trợ.

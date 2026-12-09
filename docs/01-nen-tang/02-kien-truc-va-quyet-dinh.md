# Kiến trúc và quyết định nền tảng

**Trạng thái:** tài liệu sống · **Áp dụng:** v1–v3

## Kiến trúc vận hành

```mermaid
flowchart LR
    Customer[Khách hàng] --> FE[Frontend Vinext / Cloudflare Workers]
    Staff[Nhân viên] --> FE
    FE --> API[FastAPI]
    API --> DB[(SQLite local / PostgreSQL)]
    API --> Engine[LangGraph rule engine]
    API --> Assistant[Assistant service]
    Assistant --> LLM[LLM fallback: Mistral Small 2603 → GPT-5.6 Terra → Gemini 2.5 Flash]
    Assistant --> RAG[Hybrid policy retrieval]
    RAG --> Docs[policy_docs Markdown + ChromaDB]
    Engine --> Ledger[Sổ kép và audit trail]
```

Frontend gọi API qua `NEXT_PUBLIC_API_URL`; đây là biến build-time. Backend giữ toàn bộ quy tắc nghiệp vụ, xác thực, ownership guard, sổ cái và dữ liệu trạng thái.

Mọi bề mặt AI dùng chung thứ tự provider cố định: Mistral `mistral-small-2603`, OpenAI `gpt-5.6-terra`, sau đó Gemini `gemini-2.5-flash`. Provider không có key sẽ bị bỏ qua; provider lỗi sẽ chuyển sang tầng kế tiếp. Groq và `whisper-large-v3-turbo` không còn thuộc runtime hoặc cấu hình production.

## Ranh giới tin cậy

| Thành phần | Được làm | Không được làm |
|---|---|---|
| Rule engine | Đọc dữ liệu, phân loại, đề xuất | Tự ghi hoàn tiền |
| LLM | Phân loại đề xuất hoặc trả lời trên context chính sách | Tạo ticket, quyết định hoàn tiền, bịa nguồn/bằng chứng |
| Nhân viên | Duyệt, từ chối, yêu cầu thông tin, xử lý thủ công | Vượt quyền cấp hoặc xem dữ liệu không được phép |
| Giao diện | Hiển thị và gọi API | Thay thế kiểm tra quyền hoặc kiểm tra bất biến ở backend |

## Quyết định cần giữ

1. **Không dùng n8n làm runtime quyết định.** Đồ thị quyết định và guardrail ở mã nguồn/runtime có test; n8n không là đường thực thi tiền.
2. **LLM chỉ hỗ trợ, không diễn giải hay thay thế workflow.** Workflow và số tiền dùng dữ liệu/tool có kiểm soát.
3. **Workflow là dữ liệu phiên bản hóa.** Thay đổi phải validate, mô phỏng, ký/duyệt và gắn version vào ticket.
4. **Ticket ghim workflow version.** Không diễn giải lại ticket cũ bằng rule mới.
5. **Sổ kép là nguồn sự thật về số dư.** Job đối soát chỉ cảnh báo, không âm thầm tự sửa.
6. **Phân tách quyền viết luật và duyệt luật.** Người đề xuất không tự kích hoạt workflow.
7. **NLU chỉ đề xuất, khách xác nhận.** Nhãn nhận diện luôn là input để form tiếp nhận, không phải lệnh nghiệp vụ.
8. **Khóa hội thoại khi chờ xử lý.** Guard chạy ở service/API, không chỉ là ô input bị mờ.
9. **Tóm tắt AI không phải bằng chứng.** Transcript/audit gốc append-only là nguồn tra cứu.

## An toàn dữ liệu

- Xác thực khách qua OTP demo và nhân viên qua session/passcode; production bắt buộc thay secrets mặc định.
- Owner guard nằm ở service/API cho đọc wallet, transaction, ticket, conversation và message.
- `security_officer` là vai trò riêng cho các case nghi ngờ gian lận.
- Không log API key hoặc nội dung prompt hệ thống; dữ liệu khách đưa vào LLM được coi là dữ liệu không đáng tin và được giới hạn phạm vi.

## Tài liệu liên quan

- Nghiệp vụ: [Tiếp nhận và xử lý khiếu nại](../02-nghiep-vu/01-tiep-nhan-va-xu-ly-khieu-nai.md)
- Kỹ thuật: [API, dữ liệu và bảo mật](../03-ky-thuat/02-api-du-lieu-va-bao-mat.md)
- AI/RAG: [AI, RAG và quan sát](../03-ky-thuat/03-ai-rag-va-quan-sat.md)

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AssistantMarkdown } from "../app/features/assistant/AssistantMarkdown";

describe("AssistantMarkdown", () => {
  it("render Markdown chính sách cơ bản mà không parse HTML thô", () => {
    render(<AssistantMarkdown>{"## Thời hạn\n\n- **30 ngày** xử lý\n- Mã `TT23-15A-SLA30`\n\n<script>alert(1)</script>"}</AssistantMarkdown>);
    expect(screen.getByRole("heading", { name: "Thời hạn" })).toBeInTheDocument();
    expect(screen.getByText("30 ngày").tagName).toBe("STRONG");
    expect(screen.getByText("TT23-15A-SLA30").tagName).toBe("CODE");
    expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
  });
});

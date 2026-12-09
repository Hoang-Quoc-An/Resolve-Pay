import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ConversationEvidence } from "../app/features/complaints/ConversationEvidence";
import type { ConversationTranscript } from "../types";

const transcript: ConversationTranscript = {
  conversationId: "CNV-011",
  ticketId: "TCK-CNV-D5",
  phase: "LOCKED",
  lockedReason: "PENDING_HUMAN_REVIEW",
  messages: [
    {
      messageId: "MSG-0054",
      role: "customer",
      body: "Số tiền đúng là 550 nghìn.",
      createdAt: "2026-08-18T10:30:00Z",
      ticketState: null,
    },
  ],
};

describe("I16 — summary AI luôn đi cùng transcript gốc", () => {
  it("không render summary nếu transcript không tải được", () => {
    render(
      <ConversationEvidence
        transcript={null}
        transcriptError="Không tải được transcript"
        summary="Bản tóm tắt không được phép hiện một mình"
        summaryError={null}
      />,
    );

    expect(screen.queryByText("AI tóm tắt")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Transcript đầy đủ")).not.toBeInTheDocument();
  });

  it("không render summary nếu endpoint transcript báo lỗi dù còn dữ liệu cũ", () => {
    render(
      <ConversationEvidence
        transcript={transcript}
        transcriptError="Không tải được transcript"
        summary="Bản tóm tắt không được phép hiện một mình"
        summaryError={null}
      />,
    );

    expect(screen.queryByText("AI tóm tắt")).not.toBeInTheDocument();
  });

  it("giữ transcript và báo rõ khi tải summary thất bại", () => {
    render(
      <ConversationEvidence
        transcript={transcript}
        transcriptError={null}
        summary={null}
        summaryError="Máy chủ tạm thời không phản hồi."
      />,
    );

    expect(screen.getByLabelText("Transcript đầy đủ")).toBeInTheDocument();
    expect(screen.getByText("MSG-0054")).toBeInTheDocument();
    expect(screen.getByText(/chưa tải được tóm tắt AI/i)).toBeInTheDocument();
    expect(screen.queryByText("AI tóm tắt")).not.toBeInTheDocument();
  });
});

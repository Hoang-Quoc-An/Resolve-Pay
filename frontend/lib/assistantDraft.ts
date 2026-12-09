"use client";

import type { ComplaintCategory } from "../types";

const KEY = "resolvepay.assistant-complaint-draft";

export type AssistantComplaintDraft = { category: ComplaintCategory; note: string };

export function saveAssistantComplaintDraft(draft: AssistantComplaintDraft): void {
  window.sessionStorage.setItem(KEY, JSON.stringify(draft));
}

export function takeAssistantComplaintDraft(): AssistantComplaintDraft | null {
  const raw = window.sessionStorage.getItem(KEY);
  window.sessionStorage.removeItem(KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as AssistantComplaintDraft;
    return typeof value.note === "string" && typeof value.category === "string" ? value : null;
  } catch {
    return null;
  }
}

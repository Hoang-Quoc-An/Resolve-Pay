"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

/** Lối vào từ biểu mẫu: mở trợ lý ở chế độ tạo khiếu nại. */
export default function ComplaintAssistantRedirect() {
  const router = useRouter();
  useEffect(() => { router.replace("/tro-ly?mode=complaint"); }, [router]);
  return null;
}

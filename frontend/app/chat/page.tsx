"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

/** Giữ bookmark cũ; trợ lý nay là khu vực độc lập. */
export default function LegacyChatPage() {
  const router = useRouter();
  useEffect(() => { router.replace("/tro-ly"); }, [router]);
  return null;
}

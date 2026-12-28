"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** 예전 주소(/upcoming/)로 들어오면 공지의 예정 공지 탭(/list/?view=upcoming)으로 보낸다. */
export function UpcomingRedirect() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/list/?view=upcoming");
  }, [router]);

  return null;
}

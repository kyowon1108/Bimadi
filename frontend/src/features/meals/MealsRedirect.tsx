"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

function MealsRedirectInner() {
  const router = useRouter();
  const params = useSearchParams();
  const week = params.get("week");

  useEffect(() => {
    const qs = week ? `?week=${encodeURIComponent(week)}` : "";
    router.replace(`/meals/${qs}`);
  }, [router, week]);

  return null;
}

/** 예전 주소(/campus/, /reservations/)로 들어오면 ?week=을 지키며 /meals/로 보낸다. */
export function MealsRedirect() {
  return (
    <Suspense>
      <MealsRedirectInner />
    </Suspense>
  );
}

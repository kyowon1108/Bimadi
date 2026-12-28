"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect } from "react";
import { useSeoulToday } from "@/app/list/useSeoulToday";
import { guideHref } from "@/features/guide/guideLinks";
import { SituationHero } from "./SituationHero";
import { nextActiveLeadRange } from "./home/guideHomeModel";
import type { LeadSituation } from "./themeApi";

const DAY_MS = 24 * 60 * 60 * 1000;
// 서버도 1분 동안은 같은 답을 준다
const SERVER_KEEPS_MS = 65_000;

/** 켜 둔 채로 마감 시각이 지나면 다음 상황으로 바꾼다. */
function useNextLeadAfter(endsAt: string) {
  const qc = useQueryClient();
  useEffect(() => {
    if (!endsAt) return;
    const end = Date.parse(`${endsAt.length > 10 ? endsAt.slice(0, 16) : `${endsAt}T23:59`}:00+09:00`);
    const wait = end - Date.now();
    if (!(wait > 0 && wait < DAY_MS)) return;
    const timer = window.setTimeout(() => {
      void qc.invalidateQueries({ queryKey: ["themes"] });
    }, wait + SERVER_KEEPS_MS);
    return () => window.clearTimeout(timer);
  }, [endsAt, qc]);
}

/** 가이드 첫 화면의 대표 카드. 지금 가장 많은 학생에게 급한 상황 하나로 간다. */
export function GuideLead({ lead }: { lead: LeadSituation }) {
  const today = useSeoulToday();
  const { endsAt } = nextActiveLeadRange(lead.when);
  useNextLeadAfter(endsAt);
  return (
    <Link
      href={guideHref(lead.theme, lead.id)}
      className="pressable block w-full rounded-[12px] focus-visible:outline-offset-4"
    >
      <SituationHero situation={lead} today={today} inLink />
    </Link>
  );
}

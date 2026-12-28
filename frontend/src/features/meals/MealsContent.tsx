"use client";

import { useSmartBack } from "@/shared/lib/navOrigin";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { MealsWeek } from "./MealsWeek";

/** 학식(/meals/). 데스크톱(1024px 이상·높이 700px 이상)에서는 화면 높이에 맞춘다. */
export function MealsContent() {
  const goBack = useSmartBack("/");

  return (
    <AppShell variant="standard" title="학식" onBack={goBack} fit="lg">
      <div
        className={`${PAGE} ${PAGE_X} flex flex-col pb-2 pt-1 md:py-5 lg:py-6 [@media(min-width:1024px)_and_(min-height:700px)]:h-full [@media(min-width:1024px)_and_(min-height:700px)]:min-h-0`}
      >
        <MealsWeek onBack={goBack} />
      </div>
    </AppShell>
  );
}

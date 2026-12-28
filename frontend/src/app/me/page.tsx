"use client";

import { SettingsContent } from "@/features/settings/SettingsContent";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";

export default function MePage() {
  return (
    <AppShell title="마이">
      <div className={`${PAGE} ${PAGE_X} flex flex-col gap-6 pb-8 pt-2 md:py-6`}>
        <h1 className="sr-only text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral md:not-sr-only md:flex md:min-h-11 md:items-center">
          마이
        </h1>
        <SettingsContent />
      </div>
    </AppShell>
  );
}

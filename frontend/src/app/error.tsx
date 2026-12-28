"use client";

import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { reopen } from "@/shared/lib/reopen";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";

export default function PageError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <AppShell title="비마디">
      <div className={`${PAGE} ${PAGE_X} py-6`}>
        <StateMessage
          kind="error"
          title="화면을 열지 못했어요"
          action={
            <button type="button" className={STATE_BUTTON} onClick={() => reopen(error, reset)}>
              다시 열기
            </button>
          }
        />
      </div>
    </AppShell>
  );
}

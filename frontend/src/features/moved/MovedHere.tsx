"use client";

import { useEffect, useState } from "react";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { useReminder } from "@/features/reminders/useReminder";
import { api } from "@/shared/api/client";
import { writeTheme } from "@/shared/lib/theme";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { Sheet } from "@/shared/ui/Sheet";
import { useToast } from "@/shared/ui/Toast";
import { type Luggage, takeLuggage } from "./luggage";

/** 옛 주소에서 막 넘어온 사람. 테마를 이어받고, 알림을 쓰고 있었으면 다시 켤지 한 번만 묻는다. */
export function MovedHere() {
  const [luggage, setLuggage] = useState<Luggage | null>(null);

  useEffect(() => {
    const brought = takeLuggage();
    if (!brought) return;
    if (brought.theme !== "system") {
      writeTheme(brought.theme);
      document.documentElement.setAttribute("data-theme", brought.theme);
    }
    if (brought.oldDevice) setLuggage(brought);
  }, []);

  return luggage ? <AlarmAgain oldDevice={luggage.oldDevice} /> : null;
}

/** 알림은 주소마다 따로라 새 주소에서 다시 켜야 한다. 켜지면 옛 주소의 것은 꺼서 두 번 오지 않게 한다. */
function AlarmAgain({ oldDevice }: { oldDevice: string }) {
  const reminder = useReminder();
  const toast = useToast();
  const [open, setOpen] = useState(true);
  const [busy, setBusy] = useState(false);

  const turnOn = async () => {
    setBusy(true);
    const result = await reminder.ensureOn();
    setBusy(false);
    setOpen(false);
    if (result === "on") api.turnPushOff(oldDevice).catch(() => {});
    else if (result === "guide") reminder.openGuide();
    else if (result === "blocked") toast("브라우저 설정에서 비마디의 알림을 허용해 주세요.", { failed: true });
    else if (result === "failed") toast("알림을 켜지 못했어요.", { failed: true });
  };

  return (
    <>
      <Sheet
        open={open}
        onClose={() => setOpen(false)}
        title="알림 다시 켜기"
        footer={
          <button
            type="button"
            disabled={busy}
            aria-busy={busy || undefined}
            onClick={() => void turnOn()}
            className={`${BUTTON_PRIMARY} pressable w-full`}
          >
            알림 켜기
          </button>
        }
      >
        <p className="break-keep pb-2 text-[16px] leading-[1.5] text-fg-neutral-muted">
          주소가 bimadi.app으로 바뀌었어요
        </p>
      </Sheet>
      <HomeScreenGuide open={reminder.guide} onClose={reminder.closeGuide} />
    </>
  );
}

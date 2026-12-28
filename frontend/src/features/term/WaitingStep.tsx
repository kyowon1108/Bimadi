"use client";

import { ArrowUpRight, Bell } from "@phosphor-icons/react";
import { isHttpUrl } from "@/features/questions/questionLinks";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { pushFailureText } from "@/features/reminders/pushFailure";
import { useReminder } from "@/features/reminders/useReminder";
import type { TermPosting } from "@/shared/api/types";
import { formatPosted } from "@/shared/lib/format";
import { BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { useToast } from "@/shared/ui/Toast";
import { WIDE } from "./StepDoor";
import { useFollowTask } from "./useTerm";

/** 신청한 사람에게는 다음 공지를 저절로 알린다. 이 기기의 알림이 꺼져 있을 때만 켜는 단추를 보인다. */
export function StepAlert() {
  const reminder = useReminder();
  const toast = useToast();
  if (!reminder.ready) return <div aria-hidden className="min-h-12" />;
  if (reminder.on) {
    return (
      <p className="flex min-h-12 items-center gap-2 text-[15px] font-semibold text-fg-neutral">
        <Bell size={20} weight="fill" aria-hidden className="shrink-0 text-fg-brand" />
        공지 알림 켜짐
      </p>
    );
  }
  const turnOn = async () => {
    const failure = pushFailureText(await reminder.ensureOn());
    if (failure) toast(failure, { failed: true });
  };
  return (
    <>
      <button type="button" onClick={() => void turnOn()} className={`${BUTTON_SECONDARY} ${WIDE}`}>
        <Bell size={20} aria-hidden className="shrink-0" />
        공지 알림 받기
      </button>
      <HomeScreenGuide open={reminder.guide} onClose={reminder.closeGuide} />
    </>
  );
}

/** 아직 공지가 올라오지 않은 학기 할 일(예: 등록금 납부)의 `공고 알림 받기` 줄. */
export function NoticeAnnouncementRow({
  taskKey,
  followed,
}: {
  taskKey: string;
  followed: boolean;
}) {
  const { toggleFollow, pending, ready, deviceOn, guide, closeGuide } = useFollowTask();
  if (!ready) return <div aria-hidden className="min-h-12" />;
  const active = followed && deviceOn;

  return (
    <>
      <button
        type="button"
        aria-pressed={active}
        aria-disabled={pending || undefined}
        onClick={() => void toggleFollow(taskKey, !active)}
        className="pressable flex min-h-12 w-full cursor-pointer items-center justify-between gap-3 py-3 text-left text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral transition-colors"
      >
        <span className="flex min-w-0 items-center gap-2">
          <Bell
            size={18}
            weight={active ? "fill" : "bold"}
            aria-hidden
            className={`shrink-0 ${active ? "text-fg-brand" : "text-fg-neutral-muted"}`}
          />
          <span>{active ? "공고 알림 끄기" : "공고 알림 받기"}</span>
        </span>
      </button>
      <HomeScreenGuide open={guide} onClose={closeGuide} />
    </>
  );
}

/** 지난 해에 올라온 날. 올해 날짜를 짐작해 적지 않는다. */
export function PastPostings({ past }: { past: TermPosting[] }) {
  if (past.length === 0) return null;
  return (
    <section aria-labelledby="task-past">
      <h3 id="task-past" className="text-[14px] font-semibold leading-[1.45] text-fg-neutral-muted">
        지난 공지
      </h3>
      <ul className="tnum">
        {past.map((posting) => {
          const body = (
            <>
              <span className="min-w-0 flex-1 break-keep text-[15px] leading-[1.4] text-fg-neutral">
                {posting.term}
              </span>
              <span className="shrink-0 text-[14px] text-fg-neutral-muted">
                {formatPosted(posting.posted_at)}
              </span>
            </>
          );
          const row = "flex min-h-[52px] items-center gap-3";
          return (
            <li key={posting.id} className="border-b border-stroke-neutral-muted">
              {isHttpUrl(posting.source_url) ? (
                <a
                  href={posting.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`${posting.term} 공지, ${formatPosted(posting.posted_at)} (새 창)`}
                  className={`${row} hover:bg-layer-fill`}
                >
                  {body}
                  <ArrowUpRight size={14} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
                </a>
              ) : (
                <div className={row}>{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

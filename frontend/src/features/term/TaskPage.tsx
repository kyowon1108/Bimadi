"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { SchedulePicker } from "@/features/notices/SchedulePicker";
import { api } from "@/shared/api/client";
import type { TermStep, TermTask } from "@/shared/api/types";
import { SETTLE_MS } from "@/shared/lib/doubleTap";
import { BUTTON_PRIMARY, BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { BackToTodo, handleDetailEscape } from "./BackToTodo";
import { ComingTaskView } from "./ComingTaskView";
import { LooseDeadlineChecks, StepCheckRows } from "./StepChecks";
import { NamedStepBar } from "./StepBar";
import { KlasPathRow, PrimaryStepDoor, TaskConnectedRows, WIDE } from "./StepDoor";
import { TaskArt } from "./TaskArt";
import { TaskIcon } from "./TaskIcon";
import { TaskNoticeSections } from "./TaskNoticeSections";
import { buildTaskPageModel, taskFactsNoticeId } from "./taskPageData";
import { stepDate, stepDue, taskTitle } from "./termText";
import { useDismissTask, useMarkStep } from "./useTerm";
import { NoticeAnnouncementRow, PastPostings, StepAlert } from "./WaitingStep";

type OpenNotice = (id: string) => void;

/** 마감이 지났는데 신청 여부를 적지 않은(`확인 필요`) 단계의 두 단추. */
function NeedsAnswerButtons({
  pending,
  onDone,
  onDismiss,
}: {
  pending: boolean;
  onDone: () => void;
  onDismiss: () => void;
}) {
  const shownAt = useRef(0);
  useEffect(() => {
    shownAt.current = performance.now();
  }, []);
  const finish = () => {
    if (!pending && performance.now() - shownAt.current > SETTLE_MS) onDone();
  };
  const skip = () => {
    if (!pending && performance.now() - shownAt.current > SETTLE_MS) onDismiss();
  };
  return (
    <div className="flex flex-col gap-2.5">
      <button
        type="button"
        aria-disabled={pending || undefined}
        onClick={finish}
        className={`${BUTTON_PRIMARY} ${WIDE}`}
      >
        신청 완료
      </button>
      <button
        type="button"
        aria-disabled={pending || undefined}
        onClick={skip}
        className={`${BUTTON_SECONDARY} ${WIDE}`}
      >
        신청 안 함
      </button>
    </div>
  );
}

/** 지금 단계의 이름, 남은 날(`D-32`), 날짜(`2.1 ~ 2.9 (화)`). 제목과 같으면 두 번 적지 않는다. */
function CurrentStepHeading({ task, step }: { task: TermTask; step: TermStep }) {
  const due = stepDue(step);
  const date = stepDate(step);
  const sameAsTaskTitle = task.steps.length === 1 && step.title === taskTitle(task);
  const dateText = `${date}${step.is_edited ? " (수정됨)" : ""}`;

  if (sameAsTaskTitle) {
    if (!date && !due.text) return null;
    return (
      <section aria-label="일정">
        <div className="flex items-baseline justify-between gap-4">
          {date && (
            <p className="min-w-0 break-keep text-[20px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral tnum">
              {dateText}
            </p>
          )}
          {due.text && (
            <span
              className={`shrink-0 text-[20px] font-bold tnum ${
                due.urgent ? "text-fg-critical" : "text-fg-neutral"
              }`}
            >
              {due.text}
            </span>
          )}
        </div>
      </section>
    );
  }

  return (
    <section aria-labelledby="task-now">
      <div className="flex items-baseline justify-between gap-4">
        <h3
          id="task-now"
          tabIndex={-1}
          className="min-w-0 break-keep text-[20px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral"
        >
          {step.title}
        </h3>
        {due.text && (
          <span
            className={`shrink-0 text-[20px] font-bold tnum ${
              due.urgent ? "text-fg-critical" : "text-fg-neutral"
            }`}
          >
            {due.text}
          </span>
        )}
      </div>
      {date && (
        <p className="mt-1 break-keep text-[15px] leading-[1.45] text-fg-neutral-muted tnum">
          {dateText}
        </p>
      )}
    </section>
  );
}

/** 할 일 하나의 화면. 폰에서는 한 화면을, 데스크톱에서는 오른쪽 칸을 차지한다. */
export function TaskPage({
  task,
  onClose,
  onOpenNotice,
}: {
  task: TermTask;
  onClose: () => void;
  onOpenNotice: OpenNotice;
}) {
  const { mark, pending: marking } = useMarkStep();
  const { dismiss, dismissing } = useDismissTask();
  const pending = marking || dismissing;
  const factsNoticeId = taskFactsNoticeId(task);
  const { data: bookmarks } = useQuery({
    queryKey: ["bookmarks"],
    queryFn: api.getBookmarks,
    enabled: task.saved_ids.length > 0,
  });
  const { data: detail } = useQuery({
    queryKey: ["notice", factsNoticeId],
    queryFn: () => api.getNoticeDetail(factsNoticeId),
    enabled: Boolean(factsNoticeId),
  });
  const [picking, setPicking] = useState(false);

  const model = useMemo(
    () =>
      buildTaskPageModel({
        task,
        detail: detail ?? null,
        bookmarks: bookmarks?.items,
      }),
    [bookmarks?.items, detail, task],
  );

  if (task.kind === "coming" && task.coming) {
    return <ComingTaskView task={task} item={task.coming} onClose={onClose} />;
  }

  const { step, loose, door, sections } = model;

  return (
    <article
      aria-labelledby="task-title"
      onKeyDown={handleDetailEscape(onClose)}
      className="flex flex-col gap-6 pb-4"
    >
      <div className="flex flex-col gap-3">
        <BackToTodo onClick={onClose} />
        <div className="flex items-center gap-4">
          <TaskArt task={task} className="aspect-[3/4] w-[72px]" />
          <div className="min-w-0 flex-1">
            <h2
              id="task-title"
              tabIndex={-1}
              className="line-clamp-3 break-keep text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral [overflow-wrap:anywhere]"
            >
              {taskTitle(task)}
            </h2>
          </div>
          <TaskIcon task={task} />
        </div>
      </div>

      <NamedStepBar task={task} />

      {!loose && step && <CurrentStepHeading task={task} step={step} />}

      {door?.kind === "klas" && <KlasPathRow path={door.path} />}

      {task.needs_answer && !loose && step ? (
        <NeedsAnswerButtons
          pending={pending}
          onDone={() => void mark(task, step.title, true)}
          onDismiss={() => void dismiss(task)}
        />
      ) : step?.waits ? (
        <StepAlert />
      ) : (
        door && <PrimaryStepDoor action={door} onOpenNotice={onOpenNotice} />
      )}

      {loose ? (
        <LooseDeadlineChecks
          task={task}
          pending={pending}
          onToggle={(title, done) => void mark(task, title, done)}
          onDismiss={(title) => void dismiss(task, title)}
        />
      ) : (
        <StepCheckRows
          task={task}
          pending={pending}
          onToggle={(title, done) => void mark(task, title, done)}
        />
      )}

      {sections.length > 0 && (
        <TaskNoticeSections key={model.factsNoticeId} sections={sections} />
      )}

      {step?.waits && <PastPostings past={step.past} />}

      <TaskConnectedRows
        noticeId={model.linkNoticeId || null}
        showNotice={model.showNoticeRow}
        canEdit={model.canEditSaved}
        onEdit={() => setPicking(true)}
        guide={model.guide}
        onOpenNotice={onOpenNotice}
        leadingRow={
          model.needsAnnouncementAlert ? (
            <NoticeAnnouncementRow
              taskKey={task.key}
              followed={Boolean(task.is_followed)}
            />
          ) : undefined
        }
      />

      {model.canEditSaved && (
        <SchedulePicker
          noticeId={model.savedNoticeId}
          open={picking}
          onClose={() => setPicking(false)}
        />
      )}
    </article>
  );
}

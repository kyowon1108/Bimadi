"use client";

import { CaretLeft } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { META_STRONG, NoticeRow, NoticeRowSkeleton } from "@/features/notices/NoticeRow";
import { cardTitle } from "@/features/notices/noticeFacts";
import { SaveButton, SaveRemoveProvider } from "@/features/notices/SaveButton";
import { findRecord, hasRegistered } from "@/features/notices/savedRecord";
import { SchedulePicker } from "@/features/notices/SchedulePicker";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { ReminderRow } from "@/features/reminders/ReminderRow";
import { useReminder } from "@/features/reminders/useReminder";
import { api } from "@/shared/api/client";
import type { BookmarkRecord } from "@/shared/api/types";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { AppShell } from "@/shared/ui/AppShell";
import { ListSection } from "@/shared/ui/List";
import type { MetaPart } from "@/shared/ui/MetaLine";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SidePanel } from "@/shared/ui/SidePanel";
import { SkeletonGroup, StaticTextTabs } from "@/shared/ui/Skeleton";
import { TextTabs } from "@/shared/ui/TextTabs";
import {
  parseSavedTab,
  registeredRowStatus,
  type SavedTab,
  savedNoticeForCard,
  splitSavedNotices,
} from "./savedGrouping";
import { useUndoRemoveBookmark } from "./useUndoRemoveBookmark";
import { withQuery } from "@/shared/lib/withQuery";

const NO_BOOKMARKS: BookmarkRecord[] = [];
const ROWS = "lg:grid lg:grid-cols-2 lg:gap-x-14 lg:[&>*:nth-child(2)]:border-t-0";
const REGISTER_BTN_MOTION =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";

const EMPTY_TITLES: Record<SavedTab, string> = {
  open: "진행 중인 공지가 없어요",
  past: "지난 공지가 없어요",
};

const SAVED_STATIC_TABS: readonly { id: SavedTab; label: string }[] = [
  { id: "open", label: "진행 중" },
  { id: "past", label: "지난 공지" },
];

function SavedSkeleton({ active = "open" }: { active?: SavedTab }) {
  return (
    <div className={`flex flex-col gap-6 ${PAGE_X}`}>
      <StaticTextTabs tabs={SAVED_STATIC_TABS} value={active} label="상태" />
      <SkeletonGroup label="찜한 공지 불러오는 중" className={ROWS}>
        {[1, 2, 3, 4].map((k) => (
          <NoticeRowSkeleton key={k} thumb />
        ))}
      </SkeletonGroup>
    </div>
  );
}

function SavedBody() {
  const router = useRouter();
  const params = useSearchParams();
  const tab = parseSavedTab(params.get("state"));
  const [pickerNoticeId, setPickerNoticeId] = useState("");

  // 꺼져 있을 때만 권한다. 켠 뒤에는 떠날 때까지 자리를 지키고, 그다음부터는 마이에 있다
  const reminder = useReminder();
  const [offersReminder, setOffersReminder] = useState(false);
  const canOffer =
    reminder.ready && !reminder.on && reminder.support !== "blocked" && reminder.support !== "none";
  useEffect(() => {
    if (canOffer) setOffersReminder(true);
  }, [canOffer]);

  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: api.getBookmarks });

  const items = bookmarks.data?.items ?? NO_BOOKMARKS;
  const { active, past } = useMemo(() => splitSavedNotices(items), [items]);
  const visibleItems = tab === "past" ? past : active;
  const noticeItems = useMemo(() => items.map(savedNoticeForCard), [items]);

  const panel = useNoticePanel({
    items: noticeItems,
    basePath: "/saved/",
  });

  const emptyActionRef = useRef<HTMLAnchorElement | null>(null);
  const pendingFocusRef = useRef<
    | { kind: "stay"; noticeId: string; selector: string }
    | { kind: "leave"; nextNoticeId: string | null; selector: string }
    | null
  >(null);

  // 줄이 드나들거나, 등록해서 `일정 등록` 단추가 사라지면 초점을 옮긴다
  const visibleSignature = useMemo(
    () => visibleItems.map((b) => `${b.notice_id}${hasRegistered(b) ? "+" : ""}`).join(","),
    [visibleItems],
  );

  useLayoutEffect(() => {
    const pending = pendingFocusRef.current;
    if (!pending) return;
    pendingFocusRef.current = null;

    if (pending.kind === "stay") {
      const { noticeId, selector } = pending;
      // 일정 창이 닫히는 중에는 바깥의 것이 초점을 받지 못한다
      const settle = (frames: number): void => {
        if (frames > 0 && document.querySelector("dialog:modal")) {
          requestAnimationFrame(() => settle(frames - 1));
          return;
        }
        if (document.activeElement !== document.body) return;
        const card = document.querySelector<HTMLElement>(`[data-notice-card="${CSS.escape(noticeId)}"]`);
        const target = card?.querySelector<HTMLElement>(selector) ?? card?.querySelector<HTMLElement>("a[href]");
        target?.focus({ preventScroll: true });
      };
      settle(30);
      return;
    }

    if (pending.nextNoticeId) {
      const card = document.querySelector<HTMLElement>(
        `[data-notice-card="${CSS.escape(pending.nextNoticeId)}"]`,
      );
      const btn =
        card?.querySelector<HTMLElement>(pending.selector) ??
        card?.querySelector<HTMLElement>("a[href]");
      if (btn) {
        btn.focus({ preventScroll: true });
        return;
      }
    }
    if (items.length === 0) {
      emptyActionRef.current?.focus({ preventScroll: true });
    } else {
      document
        .querySelector<HTMLElement>('[aria-label="상태"] button[aria-pressed="true"]')
        ?.focus({ preventScroll: true });
    }
  }, [items.length, visibleSignature]);

  const setTab = useCallback(
    (nextTab: SavedTab) => {
      if (nextTab === tab) return;
      panel.detachHistory();
      const next = new URLSearchParams(params.toString());
      if (nextTab === "open") next.delete("state");
      else next.set("state", nextTab);
      router.replace(withQuery("/saved/", next), { scroll: false });
    },
    [panel, params, router, tab],
  );

  const handleRestoring = useCallback((noticeId: string) => {
    pendingFocusRef.current = { kind: "stay", noticeId, selector: "[data-save]" };
  }, []);
  const undoRemove = useUndoRemoveBookmark(handleRestoring);

  const remove = useCallback(
    async (item: BookmarkRecord) => {
      const idx = visibleItems.findIndex((b) => b.notice_id === item.notice_id);
      const nextNeighbor = visibleItems[idx + 1] ?? visibleItems[idx - 1] ?? null;
      pendingFocusRef.current = {
        kind: "leave",
        nextNoticeId: nextNeighbor ? nextNeighbor.notice_id : null,
        selector: "[data-save]",
      };
      await undoRemove(item);
    },
    [undoRemove, visibleItems],
  );

  const removeById = useCallback(
    (noticeId: string) => {
      const target = findRecord(items, noticeId);
      if (target) void remove(target);
    },
    [items, remove],
  );

  const tabs = [
    { id: "open" as const, label: `진행 중 ${active.length}` },
    { id: "past" as const, label: `지난 공지 ${past.length}` },
  ];

  return (
    <>
      {bookmarks.isPending || !reminder.ready ? (
        <SavedSkeleton active={tab} />
      ) : bookmarks.isError && !bookmarks.data ? (
        <div className={PAGE_X}>
          <StateMessage
            kind="error"
            title="찜한 공지를 불러오지 못했어요"
            action={
              <button type="button" className={STATE_BUTTON} onClick={() => bookmarks.refetch()}>
                다시 시도
              </button>
            }
          />
        </div>
      ) : items.length === 0 ? (
        <div className={PAGE_X}>
          <StateMessage
            kind="empty"
            title="찜한 공지가 없어요"
            action={
              <Link ref={emptyActionRef} href="/list/" className={STATE_BUTTON}>
                공지 보기
              </Link>
            }
          />
        </div>
      ) : (
        <div className={`flex flex-col gap-6 ${PAGE_X}`}>
          <TextTabs label="상태" tabs={tabs} value={tab} onChange={setTab} />

          {(canOffer || offersReminder) && active.length > 0 && (
            <ListSection>
              <ReminderRow reminder={reminder} />
            </ListSection>
          )}

          {visibleItems.length === 0 ? (
            <StateMessage kind="empty" title={EMPTY_TITLES[tab]} />
          ) : (
            <SaveRemoveProvider onRemove={removeById}>
              <div className={ROWS}>
                {visibleItems.map((item) => {
                  const isRegistered = hasRegistered(item);
                  const status = registeredRowStatus(item);
                  const notice = savedNoticeForCard(item);
                  const canRegister =
                    !isRegistered &&
                    !item.notice.is_closed &&
                    item.notice.open_deadline_count > 0;
                  const note: MetaPart[] =
                    isRegistered && status
                      ? [
                          {
                            text: status.text,
                            tone: status.urgent
                              ? "font-bold text-fg-critical"
                              : status.done
                                ? META_STRONG
                                : "font-bold",
                          },
                        ]
                      : [];

                  return (
                    <NoticeRow
                      key={item.notice_id}
                      notice={notice}
                      thumb
                      due={!isRegistered}
                      selected={panel.activeId === item.notice_id}
                      onOpen={panel.open}
                      note={note}
                      trailing={
                        canRegister ? (
                          <div className="flex flex-col items-end">
                            <SaveButton notice={notice} plain className="scroll-mt-32" />
                            <button
                              type="button"
                              aria-label={`${cardTitle(notice)} 일정 등록`}
                              onClick={(e) => {
                                e.stopPropagation();
                                pendingFocusRef.current = {
                                  kind: "stay",
                                  noticeId: item.notice_id,
                                  selector: "[data-save]",
                                };
                                setPickerNoticeId(item.notice_id);
                              }}
                              className={`inline-flex h-11 min-w-11 shrink-0 cursor-pointer items-center justify-end px-2.5 ${REGISTER_BTN_MOTION}`}
                            >
                              <span className="inline-flex h-7 items-center justify-center whitespace-nowrap rounded-[6px] border border-stroke-neutral-weak bg-layer-default px-2 text-[13px] font-semibold leading-none text-fg-neutral hover:bg-layer-fill">
                                일정 등록
                              </span>
                            </button>
                          </div>
                        ) : (
                          <SaveButton notice={notice} plain className="scroll-mt-32" />
                        )
                      }
                    />
                  );
                })}
              </div>
            </SaveRemoveProvider>
          )}
        </div>
      )}

      <SchedulePicker
        noticeId={pickerNoticeId}
        open={Boolean(pickerNoticeId)}
        onClose={() => setPickerNoticeId("")}
      />

      <SidePanel {...panel.panelProps}>
        {panel.noticeId && (
          <NoticeDetailPanel
            noticeId={panel.noticeId}
            preview={panel.preview}
            onClose={panel.close}
            onSelectNotice={panel.open}
            onTitleChange={panel.setTitle}
          />
        )}
      </SidePanel>
    </>
  );
}

export function SavedContent() {
  return (
    <AppShell variant="standard" title="찜한 공지" backHref="/me/">
      <div className={`${PAGE} flex flex-col gap-6 pb-8 pt-2 md:py-6`}>
        <div
          className={`sr-only md:not-sr-only md:flex md:min-h-11 md:items-center md:gap-1 ${PAGE_X}`}
        >
          <Link
            href="/me/"
            aria-label="마이로 뒤로가기"
            className="-ml-2.5 hidden h-11 w-11 shrink-0 items-center justify-center rounded-[8px] text-fg-neutral hover:bg-layer-fill-pressed md:inline-flex"
          >
            <CaretLeft size={24} aria-hidden />
          </Link>
          <h1 className="text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral">
            찜한 공지
          </h1>
        </div>
        <Suspense fallback={<SavedSkeleton />}>
          <SavedBody />
        </Suspense>
      </div>
    </AppShell>
  );
}

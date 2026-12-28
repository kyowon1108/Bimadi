import type { BookmarkRecord, SavedDeadline } from "@/shared/api/types";

type Numbered = Pick<BookmarkRecord, "notice_id" | "copy_ids">;

/** 이 공지의 찜인가. 다른 게시판에 옮겨 올린 같은 공지도 찜은 하나다. */
export function isRecordOf(record: Numbered, noticeId: string): boolean {
  return record.notice_id === noticeId || Boolean(record.copy_ids?.includes(noticeId));
}

export function findRecord<T extends Numbered>(items: readonly T[] | undefined, noticeId: string): T | null {
  return items?.find((item) => isRecordOf(item, noticeId)) ?? null;
}

/** 일정에 등록한 마감 모두. 찜만 했으면 없다. 배포 전에 받아 둔 기록에는 하나만 적혀 있다. */
export function registeredOf(record: BookmarkRecord | null | undefined): SavedDeadline[] {
  if (!record) return [];
  if (record.deadlines) return record.deadlines.filter((d) => d.ends_at);
  if (!record.selected_ends_at) return [];
  return [
    {
      label: record.selected_deadline_label,
      starts_at: record.selected_starts_at,
      ends_at: record.selected_ends_at,
      done_at: record.applied_at || "",
    },
  ];
}

/** 일정에 등록한 마감이 하나라도 있는가. */
export function hasRegistered(record: BookmarkRecord | null | undefined): boolean {
  return registeredOf(record).length > 0;
}

import type { BookmarkRecord, DeadlineItem, NoticeDetail, SavedDeadline } from "@/shared/api/types";
import { nowInSeoul } from "@/shared/lib/format";
import { deadlineKey } from "./detail/detailHelpers";
import { registeredOf } from "./savedRecord";

export type PickerMode = "create" | "edit";

export interface PickerChoice {
  key: string;
  deadline: DeadlineItem;
  doneAt: string;
  registered: boolean;
}

function endSortKey(endsAt: string): string {
  return endsAt.length === 10 ? `${endsAt}T23:59` : endsAt;
}

function isClosedAt(
  notice: Pick<NoticeDetail, "is_closed"> | null | undefined,
  endsAt: string,
  now: string,
): boolean {
  if (notice?.is_closed) return true;
  const trimmed = endsAt.trim();
  const end = trimmed.length === 10 ? `${trimmed}T23:59` : trimmed.slice(0, 16).replace(" ", "T");
  return end < now;
}

function toSyntheticDeadline(saved: SavedDeadline, source: readonly DeadlineItem[]): DeadlineItem {
  const matched =
    source.find((d) => d.label === saved.label && d.ends_at === saved.ends_at) ??
    source.find((d) => d.ends_at === saved.ends_at);
  if (matched) return matched;
  return {
    label: saved.label || "신청",
    kind: "apply",
    kind_label: "신청",
    is_actionable: true,
    starts_at: saved.starts_at || null,
    ends_at: saved.ends_at,
    is_dept_priority: false,
    evidence_quote: "",
    from_image: false,
  };
}

/**
 * 일정 창에 보일 마감 목록.
 * - 지난 마감은 넣지 않는다.
 * - 끝낸 마감(`done_at`)은 지났더라도 함께 보여 주고 풀 수 없게 둔다.
 */
export function buildPickerChoices(
  detail: NoticeDetail | undefined,
  record: BookmarkRecord | null | undefined,
  now = nowInSeoul(),
): PickerChoice[] {
  if (!detail || detail.analysis_source === "pending") return [];

  const source = detail.deadlines ?? [];
  const openActionable = source.filter(
    (d) => d.is_actionable && !isClosedAt(detail, d.ends_at, now),
  );
  const openItems =
    openActionable.length > 0
      ? openActionable
      : detail.primary_deadline &&
          detail.primary_deadline.is_actionable &&
          !isClosedAt(detail, detail.primary_deadline.ends_at, now)
        ? [detail.primary_deadline]
        : [];

  const savedList = registeredOf(record);
  const findSaved = (d: DeadlineItem): SavedDeadline | undefined =>
    savedList.find((s) => s.label === d.label && s.ends_at === d.ends_at) ??
    (openItems.length === 1 && savedList.length === 1 && savedList[0].ends_at === d.ends_at
      ? savedList[0]
      : undefined);

  const choices: PickerChoice[] = [];
  const includedKeys = new Set<string>();

  for (const d of openItems) {
    const key = deadlineKey(d);
    if (includedKeys.has(key)) continue;
    includedKeys.add(key);
    const saved = findSaved(d);
    choices.push({
      key,
      deadline: d,
      doneAt: saved?.done_at || "",
      registered: Boolean(saved),
    });
  }

  for (const saved of savedList) {
    if (!saved.done_at) continue;
    const deadline = toSyntheticDeadline(saved, source);
    const key = deadlineKey(deadline);
    if (includedKeys.has(key)) continue;
    includedKeys.add(key);
    choices.push({
      key,
      deadline,
      doneAt: saved.done_at,
      registered: true,
    });
  }

  choices.sort((a, b) => endSortKey(a.deadline.ends_at).localeCompare(endSortKey(b.deadline.ends_at)));
  return choices;
}

export function resolveInitialPickerKeys(
  mode: PickerMode,
  choices: readonly PickerChoice[],
): string[] {
  const selectable = choices.filter((c) => !c.doneAt);
  if (mode === "create") {
    return selectable.length === 1 ? [selectable[0].key] : [];
  }
  return selectable.filter((c) => c.registered).map((c) => c.key);
}

export function hasPickerSelectionChanged(
  initialKeys: readonly string[],
  currentKeys: readonly string[],
): boolean {
  if (initialKeys.length !== currentKeys.length) return true;
  const initSet = new Set(initialKeys);
  return currentKeys.some((k) => !initSet.has(k));
}

export function hasRemovableRegistration(record: BookmarkRecord | null | undefined): boolean {
  return registeredOf(record).some((d) => !d.done_at);
}

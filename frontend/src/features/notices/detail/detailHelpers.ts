import type { QueryClient } from "@tanstack/react-query";
import type {
  DeadlineItem,
  NoticeBody as NoticeBodyData,
  NoticeDetail,
  NoticeImageItem,
  NoticeSummary,
  PastNoticeItem,
} from "@/shared/api/types";
import { deadlineStatus } from "@/shared/lib/format";
import { cardTitle } from "../noticeFacts";

export type ImageWithPosterFlag = NoticeImageItem & { is_poster?: boolean };

export const PRESS_MOTION =
  "transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";
export const IMAGE_OUTLINE = "outline outline-1 -outline-offset-1 outline-[var(--image-outline)]";

// 포스터가 뜬 뒤의 최대 높이와 스켈레톤·확인 중 단계의 높이를 같게 맞춰 밀림을 막는다.
export const COVER_STAGE_HEIGHT = {
  standaloneCover: "aspect-[5/2] min-h-[168px] max-h-[240px] md:max-h-[280px]",
  standalonePoster: "min-h-[clamp(212px,calc(36dvh_+_32px),280px)] md:min-h-[484px]",
  drawerCover: "min-h-[200px]",
  drawerPoster: "min-h-[340px]",
} as const;

const TITLE_STRIP_INVISIBLE_RE = /[\u200b\u200c\u200d\ufeff\ue000-\uf8ff\ufffd]/g;
const BODY_DIVIDER_RE = /^[-=_─━*~·•]{3,}$/;
function normalizeTitleKey(raw: string): string {
  return raw
    .replace(TITLE_STRIP_INVISIBLE_RE, "")
    .replace(/[^\p{L}\p{N}]+/gu, "")
    .toLowerCase();
}

function titleMatchKeys(detail: NoticeSummary): Set<string> {
  const keys = new Set<string>();
  const add = (value: string) => {
    const k = normalizeTitleKey(value);
    if (k.length >= 4) keys.add(k);
    const withoutPrefixTag = normalizeTitleKey(value.replace(/^\s*\[[^\]]+\]\s*/, ""));
    if (withoutPrefixTag.length >= 4) keys.add(withoutPrefixTag);
  };
  add(detail.title);
  add(cardTitle(detail));
  return keys;
}

function isIgnorableLeadingLine(line: string): boolean {
  const t = line.replace(TITLE_STRIP_INVISIBLE_RE, "").trim();
  return t.length === 0 || BODY_DIVIDER_RE.test(t) || /^[□▫]$/.test(t);
}

function stripLeadingTitleLineFromText(
  raw: string,
  keys: Set<string>,
): { text: string; removedPrefix: string; changed: boolean } {
  if (!raw || keys.size === 0) return { text: raw, removedPrefix: "", changed: false };
  let cursor = 0;
  while (cursor < raw.length) {
    const nl = raw.indexOf("\n", cursor);
    const lineEnd = nl === -1 ? raw.length : nl;
    const nextCursor = nl === -1 ? raw.length : nl + 1;
    const line = raw.slice(cursor, lineEnd);
    if (isIgnorableLeadingLine(line)) {
      cursor = nextCursor;
      continue;
    }
    if (keys.has(normalizeTitleKey(line))) {
      return {
        text: raw.slice(nextCursor).replace(/^(?:\r?\n)+/, ""),
        removedPrefix: raw.slice(0, nextCursor),
        changed: true,
      };
    }
    return { text: raw, removedPrefix: "", changed: false };
  }
  return { text: raw, removedPrefix: "", changed: false };
}

function countOccurrences(haystack: string, needle: string): number {
  if (!needle) return 0;
  let count = 0;
  let from = 0;
  while (from <= haystack.length - needle.length) {
    const idx = haystack.indexOf(needle, from);
    if (idx === -1) break;
    count += 1;
    from = idx + needle.length;
  }
  return count;
}

/** 본문 첫 줄이 제목과 같으면 중복을 없애기 위해 본문에서 뺀다. */
export function stripLeadingTitleFromBody(
  detail: NoticeSummary,
  body: NoticeBodyData | null | undefined,
  bodyText: string,
): { body: NoticeBodyData | null | undefined; bodyText: string } {
  const keys = titleMatchKeys(detail);
  const textRes = stripLeadingTitleLineFromText(bodyText, keys);
  if (!body || !Array.isArray(body.blocks) || body.blocks.length === 0) {
    return { body, bodyText: textRes.text };
  }

  let firstVisibleIdx = -1;
  for (let i = 0; i < body.blocks.length; i += 1) {
    const blk = body.blocks[i];
    if ("rows" in blk) {
      firstVisibleIdx = i;
      break;
    }
    if (blk.text.split(/\r?\n/).some((line) => !isIgnorableLeadingLine(line))) {
      firstVisibleIdx = i;
      break;
    }
  }
  if (firstVisibleIdx === -1) return { body, bodyText: textRes.text };

  const firstBlock = body.blocks[firstVisibleIdx];
  if ("rows" in firstBlock) return { body, bodyText: textRes.text };

  const stripped = stripLeadingTitleLineFromText(firstBlock.text, keys);
  if (!stripped.changed) return { body, bodyText: textRes.text };

  const hasRemainingVisible = stripped.text.split(/\r?\n/).some((line) => !isIgnorableLeadingLine(line));

  if (hasRemainingVisible) {
    const nextBlocks = body.blocks.map((blk, i) => (i === firstVisibleIdx ? { text: stripped.text } : blk));
    const nextLinks = (body.links ?? []).flatMap((link) => {
      if (
        link.block === firstVisibleIdx &&
        link.row === undefined &&
        link.col === undefined &&
        typeof link.nth === "number"
      ) {
        const removedCount = countOccurrences(stripped.removedPrefix, link.text);
        if (removedCount > 0) {
          const nextNth = link.nth - removedCount;
          return nextNth >= 0 ? [{ ...link, nth: nextNth }] : [];
        }
      }
      return [link];
    });
    return { body: { blocks: nextBlocks, links: nextLinks }, bodyText: textRes.text };
  }

  const nextBlocks = body.blocks.filter((_, i) => i !== firstVisibleIdx);
  const nextLinks = (body.links ?? []).flatMap((link) => {
    if (link.block === firstVisibleIdx) return [];
    if (typeof link.block === "number" && link.block > firstVisibleIdx) {
      return [{ ...link, block: link.block - 1 }];
    }
    return [link];
  });
  return { body: { blocks: nextBlocks, links: nextLinks }, bodyText: textRes.text };
}

export function deadlineKey(d: DeadlineItem): string {
  return `${d.label}::${d.ends_at}`;
}

/** 신청이 아직 열려 있고 원문과 다른 별도 신청 주소가 있는가 */
export function hasSeparateApplyUrl(
  detail: Pick<NoticeDetail, "is_closed" | "apply_url" | "source_url">,
): boolean {
  return !detail.is_closed && Boolean(detail.apply_url) && detail.apply_url !== detail.source_url;
}

/** 첨부파일 이름 정리: 앞의 "Attachment", 끝 확장자, "[붙임 2-1]" 괄호를 떼고 밑줄은 띄어쓰기로 바꾼다. */
export function cleanAttachmentTitle(filename: string): string {
  const cleaned = filename
    .replace(/^\s*attachment[\s_:-]*/i, "")
    .replace(/\.[a-z0-9]{2,5}$/i, "")
    .replace(/[\[【(<]\s*(붙임[^\]】)>]*?)[\]】)>]/g, " $1 ")
    .replace(/^[\[【(<]([^\]】)>]+)[\]】)>][\s_]*/, "$1 ")
    .replace(/_+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || filename;
}

export function pastNoticeYear(item: PastNoticeItem): string {
  const fromPosted = item.posted_at?.match(/^(\d{4})/)?.[1];
  if (fromPosted) return fromPosted;
  const fromEnds = item.ends_at?.match(/^(\d{4})/)?.[1];
  if (fromEnds) return fromEnds;
  return item.title.match(/((?:19|20)\d{2})/)?.[1] ?? "";
}

/** 신청하는 마감을 먼저 끝나는 차례로. 지난 것은 뒤로 보낸다. 일정 창과 같은 차례다. */
export function sortActionableDeadlines(deadlines: DeadlineItem[]): DeadlineItem[] {
  const key = (d: DeadlineItem) => (d.ends_at.length === 10 ? `${d.ends_at}T23:59` : d.ends_at);
  const isPast = (d: DeadlineItem) => Number(deadlineStatus(d.ends_at).isClosed);
  return deadlines
    .filter((d) => d.is_actionable)
    .sort((a, b) => isPast(a) - isPast(b) || key(a).localeCompare(key(b)));
}

export function resolveHeroCandidate(detail: NoticeDetail): { url: string; alt: string } | null {
  const typed = detail.images as ImageWithPosterFlag[];
  if (typed.some((img) => typeof img.is_poster === "boolean")) {
    const found = typed.find((img) => img.is_poster === true);
    return found ? { url: found.view_url, alt: found.alt || detail.title } : null;
  }
  const first = detail.images[0];
  const url = first?.view_url || detail.cover_image_url || "";
  return url ? { url, alt: first?.alt || detail.title } : null;
}

export function hasPosterStage(notice: NoticeSummary | NoticeDetail | null | undefined): boolean {
  if (!notice) return false;
  const flag = (notice as NoticeSummary & { is_poster?: boolean }).is_poster;
  if (flag === false) return false;
  if ("images" in notice && Array.isArray(notice.images)) {
    const candidate = resolveHeroCandidate(notice);
    if (!candidate?.url) return false;
    if (flag === true) return true;
    return (notice.images as ImageWithPosterFlag[]).some((img) => img.is_poster === true);
  }
  return flag === true && Boolean(notice.cover_image_url);
}

function isNoticeSummary(value: unknown): value is NoticeSummary {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as NoticeSummary).id === "string" &&
    typeof (value as NoticeSummary).cover_image_url === "string" &&
    typeof (value as NoticeSummary).source_board === "string"
  );
}

/** 목록·찜·관련 공지 캐시에서 상세 요약(표지·포스터 여부)을 찾는다. */
export function findCachedNoticeSummary(qc: QueryClient, id: string): NoticeSummary | null {
  if (!id) return null;
  for (const query of qc.getQueryCache().getAll()) {
    const data = query.state.data;
    if (!data || typeof data !== "object") continue;
    const rec = data as Record<string, unknown>;
    if (Array.isArray(rec.items)) {
      for (const item of rec.items) {
        if (isNoticeSummary(item) && item.id === id) return item;
        if (item && typeof item === "object" && "notice" in item) {
          const notice = (item as { notice?: unknown }).notice;
          if (isNoticeSummary(notice) && notice.id === id) return notice;
        }
      }
    }
    for (const key of ["similar", "same_source", "notices"] as const) {
      const list = rec[key];
      if (!Array.isArray(list)) continue;
      for (const item of list) {
        if (isNoticeSummary(item) && item.id === id) return item;
      }
    }
  }
  return null;
}

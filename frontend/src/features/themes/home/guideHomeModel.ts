import { formatStepPeriod } from "@/features/guide/periodFormat";
import type { GuidePeriod } from "@/features/guide/types";
import { deadlineStatus, isBeforeStart, isUrgent, nowInSeoul } from "@/shared/lib/format";
import type {
  AskedQuestion,
  LeadSituation,
  MoreTopicSummary,
  ThemesResponse,
  ThemeSummary,
} from "../themeApi";
import { MORE_ORDER, orderMoreTopics, orderThemes, THEME_ORDER, themeHref, themeSituationNames } from "../themeMeta";

export const GUIDE_SEARCH_HINT = "장학금, 휴학, 공모전";
export const GUIDE_EXTRA_LEAD_LIMIT = 2;
export const GUIDE_ASKED_LIMIT = 3;
export const GUIDE_THEME_SKELETON_IDS: readonly string[] = [...THEME_ORDER, ...MORE_ORDER];

export interface HomeLeads {
  primary: LeadSituation | null;
  more: LeadSituation[];
}

export interface GuideThemeRowItem {
  id: string;
  title: string;
  summary: string;
  href: string;
}

export interface LeadRowWhen {
  text: string;
  urgent: boolean;
}

/** 가이드 검색과 `/ask/?q=` 이동 주소. 통합 검색 화면으로 보낸다. */
export function guideSearchHref(query: string, exact = false): string {
  const sp = new URLSearchParams({ q: query });
  if (exact) sp.set("exact", "1");
  sp.set("tab", "ask"); // 가이드에서 찾는 사람은 방법이 궁금하다
  return `/search/?${sp.toString()}`;
}

/** 대표 상황과 그 아래 한 줄짜리 상황 둘까지를 중복 없이 고른다. */
export function selectHomeLeads(data: ThemesResponse | undefined): HomeLeads {
  if (!data) return { primary: null, more: [] };
  const raw = Array.isArray(data.leads) && data.leads.length > 0
    ? data.leads
    : data.lead
      ? [data.lead]
      : [];

  const seenKeys = new Set<string>();
  const seenNames = new Set<string>();
  const unique: LeadSituation[] = [];

  for (const item of raw) {
    const key = `${item.theme}:${item.id}`;
    const tab = item.tab.trim();
    const label = item.label.trim();
    if (seenKeys.has(key)) continue;
    if ((tab && seenNames.has(tab)) || (label && seenNames.has(label))) continue;

    seenKeys.add(key);
    if (tab) seenNames.add(tab);
    if (label) seenNames.add(label);
    unique.push(item);
    if (unique.length >= 1 + GUIDE_EXTRA_LEAD_LIMIT) break;
  }

  return {
    primary: unique[0] ?? null,
    more: unique.slice(1, 1 + GUIDE_EXTRA_LEAD_LIMIT),
  };
}

/** 대표 카드 아래 한 줄짜리 상황의 이름. */
export function leadRowLabel(lead: LeadSituation): string {
  return lead.tab.trim() || lead.label.trim();
}

/** 가장 가까운 마감의 시작/끝 시각을 뽑는다. 갈린 날이면 남은 첫 날을 쓴다. */
export function nextActiveLeadRange(
  when: GuidePeriod | null | undefined,
  now = nowInSeoul(),
): { startsAt: string; endsAt: string } {
  if (!when) return { startsAt: "", endsAt: "" };
  if (when.parts.length > 1) {
    const active = when.parts.find(
      (part) =>
        /^\d{4}-\d{2}-\d{2}/.test(part.ends_at.trim()) &&
        !deadlineStatus(part.ends_at, now).isClosed,
    );
    if (active) {
      return { startsAt: active.starts_at.trim(), endsAt: active.ends_at.trim() };
    }
  }
  return {
    startsAt: (when.starts_at || when.starts_on || "").trim(),
    endsAt: (when.ends_at || "").trim(),
  };
}

/** 대표 카드 아래 한 줄짜리 상황의 기간 글자와 사흘 안 마감 여부. */
export function formatLeadRowWhen(lead: LeadSituation, now = nowInSeoul()): LeadRowWhen {
  const text = formatStepPeriod(lead.when, "", now) || lead.big.trim();
  const { startsAt, endsAt } = nextActiveLeadRange(lead.when, now);
  if (!/^\d{4}-\d{2}-\d{2}/.test(endsAt)) {
    return { text, urgent: false };
  }
  const status = deadlineStatus(endsAt, now);
  const urgent = !isBeforeStart(startsAt, now) && isUrgent(status.dday, status.isClosed);
  return { text, urgent };
}

/** 여섯 주제 뒤에 나머지 세 주제를 고정 차례로 이어 붙인다. */
export function buildGuideThemeRows(
  items: readonly ThemeSummary[],
  more: readonly MoreTopicSummary[],
): GuideThemeRowItem[] {
  const seen = new Set<string>();
  const rows: GuideThemeRowItem[] = [];

  for (const theme of orderThemes(items)) {
    if (seen.has(theme.id)) continue;
    seen.add(theme.id);
    rows.push({
      id: theme.id,
      title: theme.title,
      summary: themeSituationNames(theme),
      href: themeHref(theme.id),
    });
  }

  for (const topic of orderMoreTopics(more)) {
    if (seen.has(topic.id)) continue;
    seen.add(topic.id);
    rows.push({
      id: topic.id,
      title: topic.title,
      summary: (topic.summary ?? "").trim(),
      href: themeHref(topic.id),
    });
  }

  return rows;
}

/** 자주 찾는 질문 세 줄을 중복 없이 추린다. */
export function selectAskedQuestions(
  asked: readonly AskedQuestion[] | undefined,
): AskedQuestion[] {
  if (!Array.isArray(asked) || asked.length === 0) return [];
  const seenIds = new Set<string>();
  const seenTexts = new Set<string>();
  const out: AskedQuestion[] = [];

  for (const item of asked) {
    const id = item.id?.trim() ?? "";
    const question = item.question?.trim() ?? "";
    if (!id || !question) continue;
    if (seenIds.has(id) || seenTexts.has(question)) continue;
    seenIds.add(id);
    seenTexts.add(question);
    out.push({ id, question });
    if (out.length >= GUIDE_ASKED_LIMIT) break;
  }

  return out;
}

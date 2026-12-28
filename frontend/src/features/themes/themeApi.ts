import type { GuideSituation } from "@/features/guide/types";
import { ApiError } from "@/shared/api/client";
import type { NoticeSummary, QuestionRow, UpcomingNoticeItem } from "@/shared/api/types";

export type ThemeId = "tuition" | "enroll" | "leave" | "major" | "grad" | "earn";

export interface ThemeDateItem {
  name: string;
  starts_on: string;
  ends_on: string;
}

export interface ThemeSummary {
  id: string;
  title: string;
  notice_count: number;
  question_count: number;
  situations?: { id: string; tab: string }[];
}

/** 가이드 첫 화면에 크게 세울 상황 */
export type LeadSituation = Pick<
  GuideSituation,
  "id" | "tab" | "mascot" | "label" | "when" | "big" | "small"
> & { theme: string; theme_title: string };

export interface MoreTopicSummary {
  id: string;
  title: string;
  summary?: string;
  question_count: number;
}

export interface AskedQuestion {
  id: string;
  question: string;
}

export interface ThemesResponse {
  items: ThemeSummary[];
  more: MoreTopicSummary[];
  lead?: LeadSituation | null;
  /** 대표 상황 셋까지. 첫째가 큰 카드 */
  leads?: LeadSituation[];
  /** 자주 찾는 질문 다섯 */
  asked?: AskedQuestion[];
}

export interface ThemeQuestionGroup {
  label: string;
  items: QuestionRow[];
}

export interface ThemeDetailResponse {
  id: string;
  title: string;
  notices_first: boolean;
  notices: NoticeSummary[];
  questions: ThemeQuestionGroup[];
  dates: ThemeDateItem[];
  coming: UpcomingNoticeItem[];
  /** 학생 상태에 따라 처음 열 상황 탭의 id */
  default_case?: string;
  situations?: GuideSituation[];
}

const READ_TIMEOUT_MS = 15_000;

function withinTime<T>(reply: Promise<T>, giveUp: () => void): Promise<T> {
  let timer = 0;
  const late = new Promise<never>((_, reject) => {
    timer = window.setTimeout(() => {
      reject(new Error("응답이 늦어요"));
      giveUp();
    }, READ_TIMEOUT_MS);
  });
  return Promise.race([reply, late]).finally(() => window.clearTimeout(timer));
}

async function parseReply<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `요청 실패 (HTTP ${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) msg = String(body.detail);
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(msg, res.status);
  }
  return res.json() as Promise<T>;
}

async function requestThemeJson<T>(url: string): Promise<T> {
  const stop = new AbortController();
  const read = async () =>
    parseReply<T>(
      await fetch(url, {
        credentials: "include",
        signal: stop.signal,
        headers: { "Content-Type": "application/json" },
      }),
    );
  return withinTime(read(), () => stop.abort());
}

export const themeApi = {
  getThemes: () => requestThemeJson<ThemesResponse>("/api/v1/themes"),
  getThemeDetail: (id: string) =>
    requestThemeJson<ThemeDetailResponse>(`/api/v1/themes/${encodeURIComponent(id)}`),
};

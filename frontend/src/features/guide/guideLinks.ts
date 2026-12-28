import { deadlineStatus } from "@/shared/lib/format";
import type { GuidePeriod } from "./types";

const KNOWN_HOST_LABELS: Readonly<Record<string, string>> = {
  "kosaf.go.kr": "한국장학재단",
  "klas.kw.ac.kr": "KLAS",
  "oia.kw.ac.kr": "국제교류팀",
  "sangdam.kw.ac.kr": "학생상담실",
  "kw.ac.kr": "광운대 누리집",
  "cert.kw.ac.kr": "증명서 발급",
  "kw.certpia.com": "증명서 발급",
  "yebigun1.mil.kr": "예비군 누리집",
  "work24.go.kr": "고용24",
  "gov.kr": "정부24",
};

/** 주제와 상황 id로 가이드 주소(`/theme/?id=leave&case=return`)를 만든다. */
export function guideHref(theme: string, id?: string): string {
  const base = `/theme/?id=${encodeURIComponent(theme)}`;
  const cleanId = id?.trim() ?? "";
  return cleanId ? `${base}&case=${encodeURIComponent(cleanId)}` : base;
}

/** 아직 안 열렸으면 여는 날, 열렸으면 마감일로 일정 화면 주소를 만든다. */
export function periodScheduleHref(when: GuidePeriod | null | undefined): string {
  if (!when) return "/schedule/";
  const start = when.starts_on?.trim().slice(0, 10) ?? "";
  const end = when.ends_at?.trim().slice(0, 10) ?? "";
  const day = /^\d{4}-\d{2}-\d{2}$/.test(start) && deadlineStatus(start).dday > 0
    ? start
    : /^\d{4}-\d{2}-\d{2}$/.test(end)
      ? end
      : "";
  return day ? `/schedule/?date=${encodeURIComponent(day)}` : "/schedule/";
}

/** 외부 링크 단추에 쓸 짧은 이름. */
export function formatExternalUrlLabel(rawUrl: string): string {
  try {
    const host = new URL(rawUrl).hostname.replace(/^www\./i, "").toLowerCase();
    const direct = KNOWN_HOST_LABELS[host];
    if (direct) return direct;
    for (const [domain, label] of Object.entries(KNOWN_HOST_LABELS)) {
      if (host.endsWith(`.${domain}`)) return label;
    }
    return host || rawUrl;
  } catch {
    return rawUrl.replace(/^https?:\/\/(?:www\.)?/i, "").split("/")[0] || rawUrl;
  }
}

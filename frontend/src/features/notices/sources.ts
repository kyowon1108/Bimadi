import type { NoticeSummary } from "@/shared/api/types";
import { MASCOT_COLORS } from "./mascotColors";

/** 포스터가 없을 때 쓰는 마스코트 그림. 파일은 /mascot/{kind}-{n}.webp 이고 분류마다 네 장이다. */
const KINDS = ["money", "experience", "career", "academic", "global", "life"] as const;
export const PER_KIND = 4;
type Kind = (typeof KINDS)[number];

export interface Still {
  src: string;
  backdrop: string;
}

/** 같은 번호는 늘 같은 자리를 고른다. */
export function pick(id: string, count: number): number {
  let h = 0x811c9dc5;
  for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193);
  h = Math.imul(h ^ (h >>> 15), 0x85ebca6b);
  return ((h ^ (h >>> 13)) >>> 0) % count;
}

function kindOf(notice: NoticeSummary): Kind {
  const known = KINDS.find((kind) => kind === notice.purpose);
  if (known) return known;
  if (notice.purpose === "learn") return "experience";
  const text = `${notice.board_label} ${notice.department} ${notice.title}`;
  if (/장학/.test(text)) return "money";
  if (/국제|글로벌|교환|어학|해외/.test(text)) return "global";
  if (/취업|인턴|현장실습|채용|경력/.test(text)) return "career";
  if (/공모|대회|해커톤|서포터즈|봉사|특강|부트캠프/.test(text)) return "experience";
  return "academic";
}

export function mascot(name: string): Still {
  return { src: `/mascot/${name}.webp`, backdrop: MASCOT_COLORS[name] ?? "transparent" };
}

export function stillFor(notice: NoticeSummary): Still {
  return mascot(`${kindOf(notice)}-${pick(notice.id, PER_KIND) + 1}`);
}

/** 올린 곳 이름 */
export function sourceName(notice: NoticeSummary): string {
  return notice.department || notice.board_label;
}

import { formatDotDate, weekdayOf } from "@/shared/lib/format";
import type { NoticeValues } from "./adminApi";

/** 읽은 값 한 줄. 화면에 보이는 글자가 곧 견주는 글자다 */
export interface ValueLine {
  text: string;
  /** 마감의 이름과 종류 */
  name?: string;
  /** 원문에서 옮긴 말. 앞뒤를 견줄 때는 보지 않는다 */
  quote?: string;
}

export interface ValueField {
  title: string;
  now: ValueLine[];
  before: ValueLine[];
  isChanged: boolean;
}

/** 2027.1.7 (목) 23:59. 해나 시각을 잘못 읽은 것도 보여야 해서 학생 화면처럼 줄이지 않는다 */
function exactDay(raw: string): string {
  const day = formatDotDate(raw);
  const time = raw.trim().slice(11, 16);
  return /^\d{4}-\d{2}-\d{2}/.test(raw.trim()) ? `${day} (${weekdayOf(raw)})${time ? ` ${time}` : ""}` : raw;
}

/** 같은 날이면 끝은 시각만 적는다. 2027.2.18 (목) 10:00 ~ 15:00 */
function exactSpan(starts: string | null, ends: string): string {
  if (!starts || starts === ends) return exactDay(ends);
  const isOneDay = starts.length > 10 && ends.length > 10 && starts.slice(0, 10) === ends.slice(0, 10);
  return `${exactDay(starts)} ~ ${isOneDay ? ends.slice(11, 16) : exactDay(ends)}`;
}

function deadlineLines({ deadlines }: NoticeValues): ValueLine[] {
  return deadlines.map((d) => ({
    name: `${d.label} (${d.kind_label})`,
    text: exactSpan(d.starts_at, d.ends_at),
    quote: d.evidence_quote || (d.from_image ? "그림" : ""),
  }));
}

const oneLine = (text: string): ValueLine[] => (text.trim() ? [{ text: text.trim() }] : []);

const FIELDS: { title: string; lines: (values: NoticeValues) => ValueLine[] }[] = [
  { title: "마감", lines: deadlineLines },
  { title: "금액", lines: (v) => oneLine(v.benefit_text) },
  { title: "대상", lines: (v) => v.eligibility.flatMap(oneLine) },
  { title: "신청 링크", lines: (v) => oneLine(v.apply_url) },
];

export const lineKey = ({ name = "", text }: ValueLine): string => `${name}\n${text}`;

/** 차례만 바뀐 것은 달라진 것이 아니다 */
const sameLines = (a: ValueLine[], b: ValueLine[]): boolean => {
  const keys = (lines: ValueLine[]) => JSON.stringify(lines.map(lineKey).sort());
  return keys(a) === keys(b);
};

/** 화면에 놓을 칸들. 다시 읽은 적이 없으면 달라진 칸도 없다. */
export function fieldsOf(values: NoticeValues, before?: NoticeValues | null): ValueField[] {
  return FIELDS.map(({ title, lines }) => {
    const now = lines(values);
    const old = before ? lines(before) : now;
    return { title, now, before: old, isChanged: !sameLines(now, old) };
  });
}

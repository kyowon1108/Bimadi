import {
  DIVIDER_LINE_RE,
  type LegacyBodyBlock,
  ZERO_WIDTH_AND_PUA_RE,
} from "./bodyTypes";

export const HANGUL_LIST_CHARS = "가나다라마바사아자차카타파하";
const MONTH_DAY_TAIL_RE =
  /^(\d{1,2})(?:\.(?!\d)|\s*\([월화수목금토일]\)|\s*[~∼–-]\s*\d{1,2}\.(?:\s+\d{1,2}|\d{1,2}(?:\.|\s*\()))/;
/** 번호를 뗀 나머지가 그 자체로 `2. 18.`이나 `3. 2.(화)`이면 앞의 숫자는 번호다. */
const FULL_DATE_RE = /^\d{1,2}\.\s*\d{1,2}(?:\.|\s*\([월화수목금토일]\))/;
/** `(사)한국장학회`의 `(사)`는 번호가 아니다. 띄어 쓴 `(사) 내용`만 번호로 본다. */
export const HANGUL_PAREN = "\\((?:[가나다라마바아자차카타파하]\\)|사\\)(?=\\s))";

/**
 * 숫자 번호(`1.`, `2.`)가 실제로 목록 번호인지 판별한다.
 * - `3.5 이상`처럼 소수점이거나 뒤에 공백이 없으면 번호가 아니다.
 * - `2. 18.`, `12. 9.(수)`, `3. 2.(화)`처럼 월·일 날짜로 이어지면 번호가 아니다.
 * - `1. 3일 이내 제출`, `2. 신청 방법`, `1. 2027. 2. 1.까지`는 그대로 번호다.
 */
export function isNumericListMarker(line: string, marker: string, rest: string): boolean {
  if (!/^\d{1,2}\.$/.test(marker)) return true;
  if (!/^\d{1,2}\.\s+/.test(line)) return false;
  if (FULL_DATE_RE.test(rest)) return true;
  const month = Number(marker.slice(0, -1));
  if (month >= 1 && month <= 12) {
    const dayMatch = rest.match(MONTH_DAY_TAIL_RE);
    if (dayMatch) {
      const day = Number(dayMatch[1]);
      if (day >= 1 && day <= 31) return false;
    }
  }
  return true;
}

const LEGACY_HEADING_MARKER_RE = new RegExp(
  `^(\\d{1,2}[.)]|[${HANGUL_LIST_CHARS}][.)]|[IVX]{1,4}[.)])\\s+(.+)$`,
);
const LEGACY_BULLET_MARKER_RE = new RegExp(
  `^([①-⑳]|[○●◎◇◆□■▪▫▶▷►•·*-]|\\(\\d{1,2}\\)|${HANGUL_PAREN})\\s*(.+)$`,
);
const LEGACY_NOTE_MARKER_RE = /^(※)\s*(.+)$/;

/** 깨진 글자(\ue000~\uf8ff)와 보이지 않는 글자, □ 하나뿐인 줄을 빼고 문단과 목록으로 나눈다. */
export function parseNoticeBody(raw: string): LegacyBodyBlock[] {
  if (typeof raw !== "string") return [];
  const lines = raw
    .replace(ZERO_WIDTH_AND_PUA_RE, "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => !/^[□▫]$/.test(line));

  const blocks: LegacyBodyBlock[] = [];
  let paragraphLines: string[] = [];
  let bulletItems: { marker: string; text: string }[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length > 0) {
      blocks.push({ kind: "paragraph", text: paragraphLines.join("\n") });
      paragraphLines = [];
    }
  };
  const flushBullets = () => {
    if (bulletItems.length > 0) {
      blocks.push({ kind: "bullets", items: bulletItems });
      bulletItems = [];
    }
  };

  for (const line of lines) {
    if (!line || DIVIDER_LINE_RE.test(line)) {
      flushParagraph();
      flushBullets();
      continue;
    }
    const heading = line.match(LEGACY_HEADING_MARKER_RE);
    if (heading && isNumericListMarker(line, heading[1], heading[2])) {
      flushParagraph();
      flushBullets();
      blocks.push({ kind: "heading", marker: heading[1], text: heading[2] });
      continue;
    }
    const note = line.match(LEGACY_NOTE_MARKER_RE);
    if (note) {
      flushParagraph();
      flushBullets();
      blocks.push({ kind: "note", marker: note[1], text: note[2] });
      continue;
    }
    const bullet = line.match(LEGACY_BULLET_MARKER_RE);
    if (bullet) {
      flushParagraph();
      bulletItems.push({ marker: bullet[1], text: bullet[2] });
      continue;
    }
    flushBullets();
    paragraphLines.push(line);
  }

  flushParagraph();
  flushBullets();
  return blocks;
}

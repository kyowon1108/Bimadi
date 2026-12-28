import type { QuestionDetail, RichSegment } from "@/shared/api/types";

interface NormalizedRich {
  conclusion: RichSegment[];
  paragraphs: RichSegment[][];
  conditions: RichSegment[][];
  howTo: RichSegment[][];
  differs: RichSegment[][];
}

type RichParagraphBlock =
  | { kind: "text"; segments: RichSegment[] }
  | { kind: "list"; items: RichSegment[][] };

interface KeyValueSegments {
  label: RichSegment[];
  labelText: string;
  value: RichSegment[];
}

interface ConditionFoldPlan {
  canFold: boolean;
  visibleIndices: number[];
  hiddenCount: number;
}

const SENTENCE_FALLBACK_RE = /(?<=[다요오음함됨])\.\s+(?=\S)/;
const KV_SENTENCE_END_RE = /(?:습니다|합니다|됩니다|입니다|세요|다|요)$/;
const CONCLUSION_SENTENCE_END_RE = /[다요오음함됨][.?!]?$/;

/**
 * 조건 접기 시 절대로 숨기면 안 되는 금지·제한·불가·불이익 내용 판별.
 */
const PROHIBITION_CONDITION_RE =
  /불가|금지|제외|불허|미산입|미운영|상실|폐지|낙제|초과(?!(?<=기초과)(?:학(?!기)|목|정))|제한(?!\s*없)|한정(?:되|됩|됨)|삭제(?:됨|됩니다)|만\s*(?:가능|지원|신청|참여|인정|해당)|까지만\s*인정|으로만|에서만|에만|대상(?:이)?\s*아(?:니|님|닙|닌)|안\s*(?:되|됩|됨|돼)|않습니다|않음|없습니다|없음|할\s*수\s*없|받을\s*수\s*없|될\s*수\s*없|들을\s*수\s*없|낼\s*수\s*없|쓸\s*수\s*없|취소(?:될|되|됩|됨)|에\s*한(?:합|함|해|하여)|이내|인정되지|포함되지|반영되지|산입하지|F\s*처리|학사경고|제적/;

export function segmentsText(segments: RichSegment[]): string {
  return segments.map(([text]) => text).join("");
}

export function hasBoldSegment(segments: RichSegment[]): boolean {
  return segments.some(([text, bold]) => bold && text.trim().length > 0);
}

/**
 * 결론이 `국가장학금 신청기간`처럼 문장이 아닌 제목뿐인지 판별한다.
 * 문장 종결(`다·요·오·음·함·됨`)로 끝나지 않고 굵은 값이 없을 때만 제목으로 본다.
 */
export function isTitleOnlyConclusion(segments: RichSegment[]): boolean {
  const plain = segmentsText(segments).trim();
  if (!plain) return false;
  if (hasBoldSegment(segments)) return false;
  return !CONCLUSION_SENTENCE_END_RE.test(plain);
}

/** 문자 오프셋 [start, end)로 RichSegment[]를 잘라 서버가 고른 굵기 표시를 유지한다. */
export function sliceSegments(
  segments: RichSegment[],
  start: number,
  end?: number,
): RichSegment[] {
  const total = segmentsText(segments).length;
  const from = Math.max(0, start);
  const to = end === undefined ? total : Math.min(total, end);
  if (from >= to) return [];

  const out: RichSegment[] = [];
  let cursor = 0;
  for (const [text, bold] of segments) {
    const next = cursor + text.length;
    if (next > from && cursor < to) {
      const piece = text.slice(Math.max(0, from - cursor), Math.min(text.length, to - cursor));
      if (piece) out.push([piece, bold]);
    }
    cursor = next;
    if (cursor >= to) break;
  }
  return out;
}

export function trimSegments(segments: RichSegment[]): RichSegment[] {
  const text = segmentsText(segments);
  const lead = text.length - text.trimStart().length;
  const trail = text.length - text.trimEnd().length;
  if (lead === 0 && trail === 0) return segments;
  return sliceSegments(segments, lead, text.length - trail);
}

function splitPlainSentences(raw: string): RichSegment[][] {
  const trimmed = raw.trim();
  if (!trimmed) return [];
  const parts: RichSegment[][] = [];
  let last = 0;
  const re = new RegExp(SENTENCE_FALLBACK_RE.source, "g");
  for (const m of trimmed.matchAll(re)) {
    const idx = m.index ?? 0;
    const piece = trimmed.slice(last, idx + 1).trim();
    if (piece) parts.push([[piece, false]]);
    last = idx + m[0].length;
  }
  const rest = trimmed.slice(last).trim();
  if (rest) parts.push([[rest, false]]);
  return parts;
}

function isValidSegList(value: unknown): value is RichSegment[] {
  return (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every((s) => Array.isArray(s) && typeof s[0] === "string" && typeof s[1] === "boolean")
  );
}

function isValidSegLines(value: unknown): value is RichSegment[][] {
  return Array.isArray(value) && value.length > 0 && value.every((line) => isValidSegList(line));
}

/** 서버가 준 rich를 정규화하고, rich가 없는 응답에서도 원문 필드로 안전하게 대체한다. */
export function normalizeRich(detail: QuestionDetail): NormalizedRich {
  const rich = detail.rich;
  const conclusionText = detail.conclusion ?? "";
  const paragraphsRaw = Array.isArray(detail.paragraphs) ? detail.paragraphs.filter(Boolean) : [];
  const conditionsRaw = Array.isArray(detail.conditions) ? detail.conditions.filter(Boolean) : [];
  const howToRaw = detail.how_to?.trim() ?? "";
  const differsRaw = detail.differs?.trim() ?? "";

  return {
    conclusion:
      rich && isValidSegList(rich.conclusion)
        ? rich.conclusion
        : conclusionText
          ? [[conclusionText, false]]
          : [],
    paragraphs:
      rich && isValidSegLines(rich.paragraphs)
        ? rich.paragraphs
        : paragraphsRaw.map((p) => [[p, false]]),
    conditions:
      rich && isValidSegLines(rich.conditions)
        ? rich.conditions
        : conditionsRaw.map((c) => [[c, false]]),
    howTo: rich && isValidSegLines(rich.how_to) ? rich.how_to : splitPlainSentences(howToRaw),
    differs: rich && isValidSegLines(rich.differs) ? rich.differs : splitPlainSentences(differsRaw),
  };
}

/** `"- "`로 시작하는 연속 문단을 점 목록 묶음으로 정리한다(rich 굵기 유지). */
export function groupRichParagraphBlocks(paragraphs: RichSegment[][]): RichParagraphBlock[] {
  const blocks: RichParagraphBlock[] = [];
  let listItems: RichSegment[][] = [];

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ kind: "list", items: listItems });
      listItems = [];
    }
  };

  for (const segs of paragraphs) {
    const raw = segmentsText(segs);
    const bulletMatch = raw.match(/^-\s+/);
    if (bulletMatch) {
      const stripped = sliceSegments(segs, bulletMatch[0].length);
      if (stripped.length > 0) listItems.push(stripped);
    } else {
      flushList();
      blocks.push({ kind: "text", segments: segs });
    }
  }
  flushList();
  return blocks;
}

/**
 * `이름: 값` 꼴의 줄을 나눈다.
 * URL의 콜론(`https://`), 시각(`10:00`), 괄호 안 예시(`(예: ...)`)나 문장 끝 콜론은 나누지 않는다.
 */
export function splitKeyValue(segments: RichSegment[]): KeyValueSegments | null {
  const text = segmentsText(segments);
  const colonIdx = text.indexOf(": ");
  if (colonIdx <= 0 || colonIdx > 28) return null;

  const labelText = text.slice(0, colonIdx).trim();
  if (!labelText) return null;
  if (/https?:\/\//i.test(labelText)) return null;
  if (labelText.startsWith("(")) return null;
  const openParens = (labelText.match(/\(/g) ?? []).length;
  const closeParens = (labelText.match(/\)/g) ?? []).length;
  if (openParens !== closeParens) return null;
  if (/[.?!]/.test(labelText) || KV_SENTENCE_END_RE.test(labelText)) return null;

  const value = trimSegments(sliceSegments(segments, colonIdx + 2));
  if (value.length === 0) return null;

  return {
    label: trimSegments(sliceSegments(segments, 0, colonIdx)),
    labelText,
    value,
  };
}

function isProhibitionCondition(segments: RichSegment[]): boolean {
  return PROHIBITION_CONDITION_RE.test(segmentsText(segments));
}

/**
 * 조건이 길고 많을 때만 접되, '안 된다·불가·제외·제한' 성격의 조건은 절대 접지 않는다.
 * 1개만 남는 접기는 버튼 높이만 늘리므로 최소 2개 이상 접힐 때만 접는다.
 */
export function planConditionFold(conditions: RichSegment[][]): ConditionFoldPlan {
  const allIndices = conditions.map((_, idx) => idx);
  const totalChars = conditions.reduce((sum, segs) => sum + segmentsText(segs).length, 0);
  const shouldConsiderFold =
    conditions.length >= 6 || (conditions.length >= 5 && totalChars >= 280);

  if (!shouldConsiderFold) {
    return { canFold: false, visibleIndices: allIndices, hiddenCount: 0 };
  }

  const keep = new Set<number>();
  conditions.forEach((segs, idx) => {
    if (isProhibitionCondition(segs)) keep.add(idx);
  });
  for (let i = 0; i < conditions.length && keep.size < 3; i++) {
    keep.add(i);
  }

  const hiddenCount = conditions.length - keep.size;
  if (hiddenCount < 2) {
    return { canFold: false, visibleIndices: allIndices, hiddenCount: 0 };
  }

  return {
    canFold: true,
    visibleIndices: allIndices.filter((idx) => keep.has(idx)),
    hiddenCount,
  };
}

import type { RichSegment } from "@/shared/api/types";
import { segmentsText, sliceSegments, trimSegments } from "./answerRich";
import { URL_RE } from "./inlineUrls";

type PathBlock =
  | { kind: "text"; segments: RichSegment[] }
  | {
      kind: "trail";
      before: RichSegment[];
      nodes: RichSegment[][];
      after: RichSegment[];
      /** `휴학 신청 경로는 [칩들] 입니다.` 꼴일 때 이름표와 원래 문장을 함께 넘긴다. */
      pathLabel?: string;
      fullText: string;
    }
  | { kind: "steps"; steps: RichSegment[][] };

const ENTRY_SPLIT_RE = /(?<=[^0-9.]\.)\s+(?=[가-힣A-Za-z①-⑩'"([])/g;
const LINK_PAIR_SPLIT_RE = /,\s+(?=[가-힣A-Za-z0-9·()/\s]{1,20}:\s*https?:\/\/)/g;
const ARROW_RE = /\s*(?:→|▶)\s*|\s+>\s+/g;
const BEFORE_BOUNDARY_RE = /(?:[가-힣](?:은|는|면|에서|으로|에)|\s(?:뒤|후|때)|[,.])\s+/g;
const CLAUSE_MID_RE = /(?:하고|하거나|하며|한 뒤|한 후|합니다|하세요|하십시오),?\s+/;
const MID_SENTENCE_END_RE = /[.?!]\s+(?=[가-힣A-Za-z'"([\u2460-\u2473])/;
const CIRCLED_NUM_PREFIX_RE = /^[\u2460-\u2473]\s*/;
const AFTER_BOUNDARY_RE =
  /(?:\s+(?:화면에서|메뉴에서|페이지에서|순으로|순서로|에서|으로|로)(?:\s|$|[.,)])|(?<=[가-힣A-Za-z0-9\])])(?:에서|으로|로|을|를|에|입니다|합니다|하세요|하십시오)(?=\s|$|[.,)])|\s*\(https?:\/\/|\.\s*$)/g;
const POSTPOSITION_START_RE =
  /^(?:의|에서|으로|로|을|를|에|과|와|도|만|까지|부터|이나|나|이며|며|이고|고|입니다|합니다|하세요|하십시오)(?:\s|$|[.,)])|^(?:화면에서|메뉴에서|페이지에서)(?:\s|$|[.,)])|^[)(]/;
const PATH_LABEL_BEFORE_RE = /^(.+?경로)는$/;
const TRAIL_INLINE_AFTER_MAX_CHARS = 14;
const TRAIL_NODE_PLUS_AFTER_MAX_CHARS = 24;

function splitSegmentsByRegex(segments: RichSegment[], regex: RegExp): RichSegment[][] {
  const text = segmentsText(segments);
  const re = new RegExp(regex.source, "g");
  const out: RichSegment[][] = [];
  let last = 0;
  for (const m of text.matchAll(re)) {
    const idx = m.index ?? 0;
    const part = trimSegments(sliceSegments(segments, last, idx));
    if (part.length > 0) out.push(part);
    last = idx + m[0].length;
  }
  const tail = trimSegments(sliceSegments(segments, last));
  if (tail.length > 0) out.push(tail);
  return out;
}

/**
 * `방법` 문장이 마침표 뒤 새 항목(`자료집: ... . 강의시간표: ...`)이나
 * 쉼표로 이어진 복수 링크(`학사일정: https://..., 학사 공지: https://...`)일 때 읽기 좋게 나눈다.
 */
export function splitHowToEntries(lines: RichSegment[][]): RichSegment[][] {
  const out: RichSegment[][] = [];
  for (const line of lines) {
    for (const sentence of splitSegmentsByRegex(line, ENTRY_SPLIT_RE)) {
      for (const entry of splitSegmentsByRegex(sentence, LINK_PAIR_SPLIT_RE)) {
        out.push(entry);
      }
    }
  }
  return out;
}

function stripLeadingCircledNumber(segments: RichSegment[]): RichSegment[] {
  const text = segmentsText(segments);
  const match = text.match(CIRCLED_NUM_PREFIX_RE);
  if (!match) return segments;
  return trimSegments(sliceSegments(segments, match[0].length));
}

function hasBalancedParens(text: string): boolean {
  let depth = 0;
  for (const ch of text) {
    if (ch === "(") depth++;
    else if (ch === ")") {
      depth--;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

/** `방법` 안의 메뉴 경로(`→`, `▶`, ` > `)를 앞뒤 글자를 잃지 않고 길/단계 블록으로 나눈다. */
export function parseMethodBlocks(segments: RichSegment[]): PathBlock[] {
  const text = segmentsText(segments);
  const urlSpans = [...text.matchAll(new RegExp(URL_RE.source, "g"))].map((m) => {
    const start = m.index ?? 0;
    return [start, start + m[0].length] as const;
  });

  const arrows: { start: number; end: number; isAngle: boolean }[] = [];
  for (const m of text.matchAll(new RegExp(ARROW_RE.source, "g"))) {
    const start = m.index ?? 0;
    const end = start + m[0].length;
    const isAngle = m[0].includes(">");
    if (urlSpans.some(([uStart, uEnd]) => start >= uStart && end <= uEnd)) continue;
    // `60→54` 같은 숫자 변화 화살표는 메뉴 길이 아니다.
    if (start > 0 && end < text.length && /\d/.test(text[start - 1]) && /\d/.test(text[end])) {
      continue;
    }
    if (isAngle) {
      // 닫히지 않은 `<` 뒤의 `>`(`<별지 1호>`)는 꺾쇠 괄호 끝이지 화살표가 아니다.
      const beforeArrow = text.slice(0, start);
      if (beforeArrow.lastIndexOf("<") > beforeArrow.lastIndexOf(">")) continue;
      // `성적 > 3.0`, `3.0 > 기준` 같은 비교 부등호는 화살표가 아니다.
      if (
        (start > 0 && /\d/.test(text[start - 1])) ||
        (end < text.length && /\d/.test(text[end]))
      ) {
        continue;
      }
    }
    arrows.push({ start, end, isAngle });
  }

  if (arrows.length === 0) {
    return [{ kind: "text", segments }];
  }

  const rawParts: { start: number; end: number }[] = [];
  let prev = 0;
  for (const arrow of arrows) {
    rawParts.push({ start: prev, end: arrow.start });
    prev = arrow.end;
  }
  rawParts.push({ start: prev, end: text.length });

  // 가운데 조각에 문장 끝이 있으면 서로 다른 두 문장이 한 경로로 섞인 것이므로 그냥 글로 보여 준다.
  for (let i = 1; i < rawParts.length - 1; i++) {
    const midText = text.slice(rawParts[i].start, rawParts[i].end);
    if (MID_SENTENCE_END_RE.test(midText)) {
      return [{ kind: "text", segments }];
    }
  }

  // 한 문장 안에 경로가 둘(`... 신청하고, KLAS 로그인 → ...`) 섞여 있으면 나눠서 각각 그린다.
  for (let i = 1; i < rawParts.length - 1; i++) {
    const midText = text.slice(rawParts[i].start, rawParts[i].end);
    const clauseMatch = midText.match(CLAUSE_MID_RE);
    if (clauseMatch && clauseMatch.index !== undefined) {
      const splitAt = rawParts[i].start + clauseMatch.index + clauseMatch[0].length;
      const left = sliceSegments(segments, 0, splitAt);
      const right = trimSegments(sliceSegments(segments, splitAt));
      return [...parseMethodBlocks(left), ...parseMethodBlocks(right)];
    }
  }

  const hasAngleArrow = arrows.some((a) => a.isAngle);
  const allBalancedParens = rawParts.every((p) =>
    hasBalancedParens(text.slice(p.start, p.end)),
  );
  const trimmedStart = text.trimStart();
  const hasLongMiddle = rawParts
    .slice(1, -1)
    .some((p) => text.slice(p.start, p.end).trim().length > 28);

  if ((CIRCLED_NUM_PREFIX_RE.test(trimmedStart) || hasLongMiddle) && !hasAngleArrow && allBalancedParens) {
    return [
      {
        kind: "steps",
        steps: rawParts
          .map((p) => stripLeadingCircledNumber(trimSegments(sliceSegments(segments, p.start, p.end))))
          .filter((s) => s.length > 0),
      },
    ];
  }

  // 첫 조각에서 메뉴 앞의 서술(`반영 결과는 `, `복학 처리가 끝나면 `)을 분리한다.
  const firstPart = rawParts[0];
  const firstText = text.slice(firstPart.start, firstPart.end);
  let beforeEnd = firstPart.start;
  let firstNodeStart = firstPart.start;

  if (firstText.includes("[") && firstText.trimEnd().endsWith("]")) {
    const bracketIdx = firstText.lastIndexOf("[");
    beforeEnd = firstPart.start + bracketIdx;
    firstNodeStart = beforeEnd;
  } else {
    const matches = [...firstText.matchAll(new RegExp(BEFORE_BOUNDARY_RE.source, "g"))];
    for (let i = matches.length - 1; i >= 0; i--) {
      const m = matches[i];
      const idx = (m.index ?? 0) + m[0].length;
      const candidate = firstText.slice(idx).trim();
      if (candidate.length >= 2) {
        beforeEnd = firstPart.start + idx;
        firstNodeStart = beforeEnd;
        break;
      }
    }
  }

  // 마지막 조각에서 메뉴 뒤의 조사·서술(`에서 확인합니다.`, `입니다.`)을 분리한다.
  const lastPart = rawParts[rawParts.length - 1];
  const lastText = text.slice(lastPart.start, lastPart.end);
  let lastNodeEnd = lastPart.end;
  let afterStart = lastPart.end;

  const beforeText = text.slice(0, beforeEnd);
  const unclosedParen =
    (beforeText.match(/\(/g) ?? []).length > (beforeText.match(/\)/g) ?? []).length;

  if (unclosedParen && lastText.includes(")")) {
    const closeIdx = lastText.indexOf(")");
    lastNodeEnd = lastPart.start + closeIdx;
    afterStart = lastNodeEnd;
  } else if (lastText.trimStart().startsWith("[") && lastText.includes("]")) {
    const closeIdx = lastText.indexOf("]") + 1;
    lastNodeEnd = lastPart.start + closeIdx;
    afterStart = lastNodeEnd;
  } else {
    for (const m of lastText.matchAll(new RegExp(AFTER_BOUNDARY_RE.source, "g"))) {
      const pos = m.index ?? 0;
      const prefix = lastText.slice(0, pos);
      const depth = (prefix.match(/\(/g) ?? []).length - (prefix.match(/\)/g) ?? []).length;
      if (depth === 0 && pos >= 2) {
        lastNodeEnd = lastPart.start + pos;
        afterStart = lastNodeEnd;
        break;
      }
    }
  }

  const nodeRanges: { start: number; end: number }[] = [
    { start: firstNodeStart, end: firstPart.end },
    ...rawParts.slice(1, -1),
    { start: lastPart.start, end: lastNodeEnd },
  ];

  const nodes = nodeRanges
    .map((r) => trimSegments(sliceSegments(segments, r.start, r.end)))
    .filter((s) => s.length > 0);

  if (nodes.length < 2 || nodes.some((n) => segmentsText(n).length > 26)) {
    if (!hasAngleArrow && beforeEnd === firstPart.start && allBalancedParens) {
      return [
        {
          kind: "steps",
          steps: rawParts
            .map((p) => stripLeadingCircledNumber(trimSegments(sliceSegments(segments, p.start, p.end))))
            .filter((s) => s.length > 0),
        },
      ];
    }
    return [{ kind: "text", segments }];
  }

  const before = sliceSegments(segments, 0, beforeEnd);
  const after = sliceSegments(segments, afterStart);
  const beforeTrimmed = segmentsText(before).trim();
  const afterTrimmed = segmentsText(after).trim();

  // `휴학 신청 경로는 [칩들] 입니다.` 꼴: 이름표와 칩만 시각적으로 보여 주고 원래 문장은 sr-only로 유지한다.
  const pathLabelMatch = beforeTrimmed.match(PATH_LABEL_BEFORE_RE);
  if (pathLabelMatch && /^입니다\.?$/.test(afterTrimmed)) {
    return [
      {
        kind: "trail",
        before: [],
        nodes,
        after: [],
        pathLabel: pathLabelMatch[1].trim(),
        fullText: text.trim(),
      },
    ];
  }

  // 조사로 시작하는 뒷말이 길어서 마지막 칩 뒤에 붙이지 못하면 새 줄이 조사로 시작하지 않도록 칩 없이 원래 문장으로 둔다.
  if (afterTrimmed && afterTrimmed !== "." && POSTPOSITION_START_RE.test(afterTrimmed)) {
    const lastNodeLen = Array.from(segmentsText(nodes[nodes.length - 1])).length;
    const afterLen = Array.from(afterTrimmed).length;
    if (
      afterLen > TRAIL_INLINE_AFTER_MAX_CHARS ||
      lastNodeLen + afterLen > TRAIL_NODE_PLUS_AFTER_MAX_CHARS
    ) {
      return [{ kind: "text", segments }];
    }
  }

  return [{ kind: "trail", before, nodes, after, fullText: text.trim() }];
}

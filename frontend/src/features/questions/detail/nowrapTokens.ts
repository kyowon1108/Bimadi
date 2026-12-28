/**
 * 원문 글자를 바꾸지 않고 줄 가운데서 끊기면 읽기 불편한 구간만 묶는다:
 * 1) 한국어 날짜 범위 (`2027년 2월 1일~26일`, `2026년 10월 22일~11월 5일`, `2월 18일~19일`, `2.1~2.26`)
 * 2) 날짜+요일 (`2026.9.14.(월)`, `2월 18일 (목)`)
 * 3) 전화번호 (`02-940-5150`)
 * 4) 짧은 가운뎃점 낱말(14자 이하)
 * 5) `수 있습니다.`처럼 홀로 떨어지는 구절
 */
export const NOWRAP_TOKEN_RE =
  /((?:\d{4}년\s*)?\d{1,2}월\s*\d{1,2}일\s*~\s*(?:\d{4}년\s*)?(?:\d{1,2}월\s*)?\d{1,2}일|(?:\d{4}\.\s*)?\d{1,2}\.\s*\d{1,2}\.?\s*~\s*(?:\d{4}\.\s*)?(?:\d{1,2}\.\s*)?\d{1,2}\.?|(?:(?:\d{4}\.\s*)?\d{1,2}\.\s*\d{1,2}\.?|\d{1,2}월\s*\d{1,2}일)\s*\([월화수목금토일]\)|\d{2,4}-\d{3,4}-\d{4}(?:~\d+)?|(?:[가-힣]{1,5}\s+)?수\s+(?:있|없)[가-힣]*[.?!,]?|\(?[가-힣A-Za-z0-9/]+(?:·[가-힣A-Za-z0-9/]+)+\)?[.,]?)/g;

const MIDDOT_NOWRAP_MAX_CHARS = 14;
const DATE_RANGE_NOWRAP_MAX_CHARS = 24;
const DEFAULT_NOWRAP_MAX_CHARS = 16;

export function splitNowrapTokens(text: string): string[] {
  return text.split(NOWRAP_TOKEN_RE);
}

function isDateRangeToken(token: string): boolean {
  return token.includes("~") && (token.includes("일") || /\d\.\s*\d/.test(token));
}

export function shouldKeepUnbroken(token: string): boolean {
  const length = Array.from(token).length;
  if (token.includes("·")) {
    return length <= MIDDOT_NOWRAP_MAX_CHARS;
  }
  if (isDateRangeToken(token)) {
    return length <= DATE_RANGE_NOWRAP_MAX_CHARS;
  }
  return length <= DEFAULT_NOWRAP_MAX_CHARS;
}

/**
 * 24자가 넘는 날짜 범위는 `~` 앞뒤(`2026년 12월 21일`, `~2027년 2월 26일`)로 나눠
 * 320px에서도 날짜 한가운데가 끊기지 않게 한다.
 */
export function nowrapParts(token: string): string[] {
  if (shouldKeepUnbroken(token)) {
    return [token];
  }
  if (isDateRangeToken(token)) {
    const tilde = token.indexOf("~");
    const left = token.slice(0, tilde).trimEnd();
    const right = token.slice(tilde + 1).trimStart();
    if (left && right) {
      return [left, `~${right}`];
    }
  }
  return [];
}

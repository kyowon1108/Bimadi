/** 약관과 처리방침이 함께 쓰는 문서 모양. 글은 여기 자료로만 두고 화면은 그리기만 한다. */
export interface Highlight {
  icon: HighlightIcon;
  title: string;
  text: string;
}

export type HighlightIcon =
  | "school"
  | "send"
  | "source"
  | "free"
  | "collect"
  | "purpose"
  | "keep"
  | "share"
  | "abroad"
  | "contact";

export interface TableBlock {
  /** 첫 칸이 그 줄의 이름이 된다 */
  head: readonly string[];
  rows: readonly (readonly string[])[];
}

/** `**굵게**`는 약관의 중요한 내용이다(약관법 제3조). */
export interface Article {
  id: string;
  title: string;
  /** 번호(①②)를 붙여 보일 항. 하나뿐이면 번호 없이 보인다 */
  clauses?: readonly string[];
  /** 항 아래의 호(1. 2.) */
  items?: readonly string[];
  table?: TableBlock;
  /** 표 아래의 한 줄 */
  note?: string;
}

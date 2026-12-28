/** 관심 분류(첫 설문, 마이) */
export const PURPOSES = [
  { id: "money", label: "장학금" },
  { id: "experience", label: "활동" },
  { id: "career", label: "취업" },
  { id: "academic", label: "학사" },
  { id: "global", label: "해외" },
] as const;

/** 공지 목록 분류 */
export const LIST_PURPOSES = [...PURPOSES, { id: "life", label: "생활" }] as const;

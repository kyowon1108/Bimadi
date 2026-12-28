/** 답의 `방법`에 붙이는 KLAS 메뉴 그림. 원본은 public/klas, 이름과 학번이 없는 메뉴 화면만 쓴다. */
export interface KlasMenu {
  id: string;
  path: string;
  height: number;
}

const MENUS: [KlasMenu, RegExp][] = [
  [{ id: "leave", path: "대학생활 > 학적관리 > 휴복학 신청", height: 717 }, /휴복학\s*신청/],
  [{ id: "waive", path: "대학생활 > 학습결과 > 취득학점포기 신청", height: 768 }, /취득학점포기\s*신청/],
  [{ id: "drop", path: "대학생활 > 수강관리 > 수강포기 신청", height: 768 }, /수강포기\s*신청/],
  [{ id: "exchange", path: "대학생활 > 수강관리 > 교류 학점 신청", height: 768 }, /교류\s*학점\s*신청|KLAS에서 학점교류 신청/],
  [{ id: "scholar", path: "대학생활 > 학습결과 > 장학 조회", height: 768 }, /장학\s*조회/],
  [{ id: "track", path: "대학생활 > 학적관리 > 세부전공 선택", height: 717 }, /세부전공\s*선택/],
  [{ id: "reserve", path: "학사 서비스 > 행정 서비스 > 예비군 전입신고", height: 870 }, /예비군 전입신고/],
  [{ id: "bill", path: "학사 서비스 > 등록관리 > 등록금 고지서출력", height: 617 }, /KLAS[^.]*고지서를 출력|등록금 고지서출력/],
  [{ id: "syllabus", path: "대학생활 > 수강관리 > 강의계획서 조회", height: 768 }, /강의계획서 조회/],
  [{ id: "program", path: "대학생활 > 수강관리 > 수강신청 프로그램", height: 768 }, /KLAS[^.]*(?:프로그램을 내려받|프로그램 다운로드|수강신청 프로그램(?: 메뉴)?에서 내려받)/],
  [{ id: "rank", path: "대학생활 > 학습결과 > 석차 조회", height: 768 }, /석차\s*조회/],
  [{ id: "cert", path: "학사 서비스 > 등록관리 > 등록금/교육비 증명서", height: 617 }, /등록금\/교육비 증명서/],
  [{ id: "part", path: "학사 서비스 > 등록관리 > 분할납부 고지서 출력", height: 617 }, /분할납부 고지서/],
  [{ id: "season", path: "학사 서비스 > 등록관리 > 계절수업 고지서 출력", height: 617 }, /계절수업 고지서/],
  [{ id: "major", path: "대학생활 > 학적관리 > 자율전공학부 전공 선택", height: 717 }, /자율전공학부 전공 선택/],
  [{ id: "move", path: "대학생활 > 학적관리 > 전과 신청/조회", height: 717 }, /전과 신청\/조회/],
  [{ id: "attend", path: "대학생활 > 수강관리 > 출석관리(KW출첵)", height: 768 }, /출석관리\(KW출첵\)/],
  [{ id: "grades", path: "대학생활 > 학습결과 > 수강/성적 조회", height: 768 }, /수강\/성적\s*조회/],
];

const menu = (id: string) => MENUS.find(([m]) => m.id === id)?.[0] ?? null;

// 자료에 메뉴 이름이 없는 다전공 질문. 메뉴는 KLAS에서 직접 확인했다(2026-12-26)
const DOUBLE: KlasMenu = { id: "double", path: "대학생활 > 학적관리 > 복수/부/심화전공 신청/조회", height: 717 };
const LINKED: KlasMenu = { id: "linked", path: "대학생활 > 학적관리 > 연계전공 신청/조회", height: 717 };
const MICRO: KlasMenu = { id: "micro", path: "대학생활 > 학적관리 > 마이크로전공 신청/조회", height: 717 };
const ALL_MENUS: Record<string, KlasMenu> = Object.fromEntries(
  [...MENUS.map(([m]) => m), DOUBLE, LINKED, MICRO].map((m) => [m.id, m]),
);

/** id(`leave`, `bill` 등)로 KLAS 메뉴 그림 정보를 찾는다. */
export function klasMenuById(id: string): KlasMenu | null {
  return ALL_MENUS[id.trim()] ?? null;
}
/** 단추에 쓰는 이름. `KLAS 등록금 고지서 출력` */
export function klasMenuName(menu: KlasMenu): string {
  return `KLAS ${menu.path.split(" > ").at(-1)}`;
}

const BY_QUESTION: Record<string, KlasMenu | null> = {
  // 글에 다른 메뉴 이름이 섞여 있어 직접 정한다. null은 그림을 붙이지 않는다
  "enroll-program-install": menu("program"),
  "tuition-bill-payment-method": menu("bill"),
  "season-grade-reflection": null,
  "multi-apply-eligibility": DOUBLE,
  "multi-apply-period": DOUBLE,
  "multi-minor-credits": DOUBLE,
  "multi-double-credits": DOUBLE,
  "multi-mandatory-exceptions": DOUBLE,
  "multi-cancel": DOUBLE,
  "multi-advanced-major": DOUBLE,
  "multi-linked-major": LINKED,
  "multi-social-welfare-linked": LINKED,
  "multi-micro-credits": MICRO,
};

/** 글에 나온 차례대로 최대 두 장. */
export function klasMenusFor(questionId: string, howTo: string): KlasMenu[] {
  const known = BY_QUESTION[questionId];
  if (known !== undefined) return known ? [known] : [];
  if (!howTo.includes("KLAS")) return [];
  return MENUS.map(([menu, re]) => ({ menu, at: howTo.search(re) }))
    .filter((x) => x.at >= 0)
    .sort((a, b) => a.at - b.at)
    .slice(0, 2)
    .map((x) => x.menu);
}

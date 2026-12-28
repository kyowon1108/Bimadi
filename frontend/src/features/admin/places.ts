/** 주소의 #이 곧 탭이다. 의견함은 /admin/#inbox로 바로 열린다. 묶음은 메뉴에서 여백으로 나뉜다. */
export const TAB_GROUPS = [
  {
    name: "볼 것",
    tabs: [
      { id: "today", name: "오늘", timed: false },
      { id: "inbox", name: "의견함", timed: false },
      { id: "calendar", name: "운영 달력", timed: false },
    ],
  },
  { name: "이용", tabs: [{ id: "visits", name: "방문", timed: true }] },
  {
    name: "서버",
    tabs: [
      { id: "collect", name: "수집", timed: true },
      { id: "server", name: "서버", timed: true },
    ],
  },
] as const;
export type Tab = (typeof TAB_GROUPS)[number]["tabs"][number];
export type TabId = Tab["id"];
/** 메뉴에 붙는 수. 없거나 0이면 붙이지 않는다 */
export type TabCounts = Partial<Record<TabId, number>>;

export const TABS: readonly Tab[] = TAB_GROUPS.flatMap((group): readonly Tab[] => group.tabs);

/** 합쳐진 탭의 옛 주소. 운영 달력의 링크와 저장해 둔 주소가 그대로 열린다 */
const MOVED: Record<string, TabId> = { ai: "collect", requests: "server", errors: "server", storage: "server", alerts: "server" };

/** 지금 보는 곳. 공지 하나(`#notice/53740`)는 탭에서 한 단계 들어간 곳이다. 오늘에서 열었으면 `#notice/53740@today`다 */
export interface Place {
  tab: Tab;
  noticeId: string;
}

const NOTICE = "notice/";

const HOME: TabId = "inbox";

/** 연 탭을 주소에 남긴다. 다른 탭을 거쳐 `뒤로` 오거나 새로고침해도 그 탭의 공지다. 번호의 @는 %40이 된다 */
export const noticeHash = (id: string, from: TabId = HOME): string => `#${NOTICE}${encodeURIComponent(id)}${from === HOME ? "" : `@${from}`}`;

const tabOf = (id: string): Tab | undefined => TABS.find((tab) => tab.id === (MOVED[id] ?? id));

export function placeOf(hash: string): Place {
  const name = hash.replace(/^#/, "");
  const [id, from = HOME] = name.startsWith(NOTICE) ? name.slice(NOTICE.length).split("@") : [""];
  return { tab: tabOf(id ? from : name) ?? TABS[0], noticeId: decoded(id) };
}

function decoded(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw; // 손으로 고친 주소
  }
}

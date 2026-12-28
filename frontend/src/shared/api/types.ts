export interface DeadlineItem {
  label: string;
  kind: "apply" | "document" | "result" | "event";
  kind_label: string;
  is_actionable: boolean;
  starts_at: string | null;
  ends_at: string;
  is_dept_priority: boolean;
  evidence_quote: string;
  from_image: boolean;
}

export interface NoticeAttachmentItem {
  id: string;
  filename: string;
  file_ext: string;
  delivery_mode: "direct_redirect" | "source_page_session";
  open_url: string;
  page_url: string;
  /** 다 읽지 못한 파일. 요약에 없는 내용이 있을 수 있다. */
  needs_look?: boolean;
}

export interface NoticeImageItem {
  id: string;
  alt: string;
  sort_order: number;
  view_url: string;
}

export interface OpenDeadlineSummary {
  label: string;
  starts_at: string | null;
  ends_at: string;
}

export interface MergedSourceItem {
  notice_id: string;
  board_label: string;
  title: string;
  source_url: string;
  posted_at: string;
}

export type Fit = "yes" | "no" | "check";

export interface NoticeCondition {
  text: string;
  role?: "must" | "exclude";
  fit: Fit;
}

export interface NoticeProgram {
  name: string;
  benefit_text: string;
  conditions: NoticeCondition[];
  exceptions: string[];
  /** 따로 정한 자격이 없을 때 원문이 적은 대상. `관심있는 학생`. 배포 직후의 옛 응답에는 없다 */
  open_to?: string;
}

export type NoticeDetailSlotKey = "paper" | "where" | "select" | "activity";

export interface NoticeDetailSlotItem {
  text: string;
  program: string;
}

export interface NoticeDetailSlot {
  slot: NoticeDetailSlotKey;
  items: NoticeDetailSlotItem[];
}

export interface NoticeSummary {
  id: string;
  source_board: string;
  board_label: string;
  department: string;
  college: string;
  title: string;
  /** 카드에 놓는 한 줄. 제목과 같은 말이면 서버가 본문 첫 문장으로 바꾸고, 그것도 없으면 빈 글자다. */
  summary: string;
  source_url: string;
  posted_at: string;
  purpose: string;
  purpose_label: string;
  benefit_text: string;
  primary_deadline: DeadlineItem | null;
  /** 학년을 고르지 않은 사람에게, 대표 마감이 몇 학년만의 날인지. `1학년`. 배포 전 응답에는 없다 */
  due_for?: string;
  dday: number | null;
  deadline_count: number;
  open_deadline_count: number;
  /** 아직 열린 마감이 둘 이상일 때만 전부, 아니면 빈 배열 */
  open_deadlines?: OpenDeadlineSummary[];
  eligibility_text: string;
  /** 배포 전 응답에는 없다 */
  fit?: Fit;
  cover_image_url: string;
  /** 표지가 글이 빽빽한 문서가 아니라 진짜 포스터인가 */
  is_poster: boolean;
  is_closed: boolean;
  /** 이 공지가 나에게 맞는 이유. 짧은 말 하나이고 없으면 빈 글자다. */
  match_reason: string;
  /** mine 내 학과·복수전공, similar 찜한 공지와 비슷, grade 학년만 맞음, 빈 글자면 이유 없음 */
  match_kind: "mine" | "similar" | "grade" | "";
  /** 내 학과나 복수전공 학과가 올린 글 */
  from_my_department: boolean;
  /** 다른 학과나 대학원의 게시판에만 올라온 글. 배포 전 응답에는 없다 */
  is_elsewhere?: boolean;
  bookmarked: boolean;
  analysis_source: string;
}

export interface NoticeBodyLink {
  text: string;
  url: string;
  block?: number;
  row?: number;
  col?: number;
  nth?: number;
}

export interface NoticeBodyCell {
  text: string;
  cols?: number;
  rows?: number;
  head?: boolean;
}

export type NoticeBodyBlock = { text: string } | { rows: NoticeBodyCell[][] };

export interface NoticeBody {
  blocks: NoticeBodyBlock[];
  links: NoticeBodyLink[];
}

export interface NoticeDetail extends NoticeSummary {
  /** 올린 뒤에 원문이 고쳐졌다. 배포 전 응답에는 없다 */
  is_edited?: boolean;
  apply_method: string;
  apply_url: string;
  body_text: string;
  body?: NoticeBody | null;
  eligibility: {
    summary_text: string;
    programs: NoticeProgram[];
    duties: string[];
    /** 접수를 못 하게 되는 조건이 `duties`의 몇째인가. 배포 전 응답에는 없다 */
    blocking?: number[];
    /** 배포 전 응답에는 없다 */
    details?: NoticeDetailSlot[];
  /** 한눈에 견주는 값. 인원, 기간, 장소, 접수 방법처럼 낱말 하나로 끝나는 것만 온다 */
  glance?: { label: string; value: string }[];
  };
  deadlines: DeadlineItem[];
  attachments: NoticeAttachmentItem[];
  images: NoticeImageItem[];
  merged_sources: MergedSourceItem[];
  detail_fetched: boolean;
  guide?: GuideRef | null;
}

/** 규정으로 답할 수 있는 질문의 답. 판정은 서버가 규정 자료로만 한다. */
export interface RuleAnswer {
  id: string;
  /** 무엇에 대한 답인지. 예: `B0 재수강` */
  topic: string;
  /** 이 분류나 전체를 볼 때만 답을 낸다 */
  purpose: string;
  /** yes 된다, no 안 된다, info 조건이 있다, conflict 자료가 서로 다르다 */
  verdict: "yes" | "no" | "info" | "conflict";
  conclusion: string;
  facts: { label: string; value: string; conflict: boolean }[];
  sources: { title: string; url: string }[];
  checked_on: string;
  office: { name: string; phone: string };
}

export interface AnswerResponse {
  item: RuleAnswer | null;
  questions?: QuestionRow[];
}

export interface QuestionEvent {
  title: string;
  start: string;
  end: string;
}

export interface QuestionRow {
  id: string;
  question: string;
  category: string;
  group: string;
  past: boolean;
  /** 다가오는 학사일정과 이어졌을 때만 있다 */
  event?: QuestionEvent;
}

export interface NowQuestionRow extends QuestionRow {
  event: QuestionEvent;
}

export interface QuestionSection {
  name: string;
  items: QuestionRow[];
}

export interface QuestionGroup {
  key: string;
  name: string;
  sections: QuestionSection[];
}

export interface QuestionOverviewResponse {
  now: NowQuestionRow[];
  groups: QuestionGroup[];
}

export interface QuestionSearchResponse extends Corrected {
  items: QuestionRow[];
}

export interface QuestionOffice {
  name: string;
  phone: string;
  tel: string;
}

export interface QuestionSource {
  title: string;
  url: string;
  effective_date: string;
}

export type RichSegment = [string, boolean];

export interface QuestionRich {
  conclusion: RichSegment[];
  paragraphs: RichSegment[][];
  conditions: RichSegment[][];
  how_to: RichSegment[][];
  differs: RichSegment[][];
}

export interface QuestionDetail extends QuestionRow {
  conclusion: string;
  paragraphs: string[];
  conditions: string[];
  how_to: string;
  differs: string;
  rich?: QuestionRich;
  sure: boolean;
  revised: boolean;
  office: QuestionOffice;
  sources: QuestionSource[];
  checked_on: string;
  related: QuestionRow[];
  notices: NoticeSummary[];
  shape?: AnswerShape | null;
  guide?: QuestionGuide | null;
  /** 답 가운데에 놓는 공고 한 줄. newer면 답이 쓰인 뒤에 나온 새 공고, basis면 답의 근거다 */
  announcement?: AnswerAnnouncement | null;
  /** 새 공고가 나와 접어 둔 지난 학기의 날짜. announcement가 newer일 때만 있다 */
  outdated?: OutdatedPart | null;
  /** 전화하거나 메일을 보낼 때 그대로 쓰는 글. 없으면 빈 글자 */
  ask?: string;
}

export interface AnswerAnnouncement {
  kind: "newer" | "basis";
  notice_id: string;
  title: string;
  posted_at: string;
}

export interface OutdatedPart {
  /** `2026학년도 2학기` */
  term: string;
  /** 본문(points, 없으면 paragraphs)의 몇 번째 줄 앞에 놓는가 */
  at: number;
  figure: GuideFigureData | null;
  lines: RichSegment[][];
}

export interface GuideRef {
  theme: string;
  theme_title: string;
  id: string;
  tab: string;
}

export interface QuestionGuide extends GuideRef {
  /** 0이면 단계가 아님 */
  step: number;
  steps: number;
  next: { title: string; question: string } | null;
}

export interface GuideTableFigure {
  kind: "table";
  title: string;
  rows: [string, string, string][];
}

export interface GuideScaleRow {
  label: string;
  value: string;
  ratio: number;
}

export interface GuideScaleFigure {
  kind: "scale";
  title: string;
  rows: GuideScaleRow[];
}

export interface GuideFactRow {
  icon: string;
  text: string;
}

export interface GuideFactsFigure {
  kind: "facts";
  title: string;
  rows: GuideFactRow[];
}

export type GuideFigureData = GuideTableFigure | GuideScaleFigure | GuideFactsFigure;

export interface AnswerShapeStep {
  text: RichSegment[];
  klas: string;
  url: string;
}

export interface AnswerShapeCase {
  if: string;
  then: RichSegment[];
}

export interface AnswerShape {
  short: string;
  figure: GuideFigureData | null;
  points: RichSegment[][];
  steps: AnswerShapeStep[];
  warn: RichSegment[][];
  cases: AnswerShapeCase[];
}

/** 공지를 올린 곳으로 거르기. college는 단과대학과 그 안의 모든 학과, hq는 학교 본부 */
export type NoticeScope = "all" | "dept" | "college" | "hq";

/** custom 추천순(빈 검색어일 때 기본), match 정확도순(검색할 때 기본) */
export type NoticeSort = "custom" | "deadline" | "recent" | "match";

/** 검색어를 고쳐서 찾았으면 고친 말. 그대로 찾았으면 빈 글자다. */
export interface Corrected {
  corrected: string;
}

export interface NoticeSourceDepartment {
  name: string;
  total: number;
}

/** 올린 곳 고르기. 지금 볼 수 있는(마감이 지나지 않은) 공지 수다. 0건인 학과도 온다. */
export interface NoticeSourcesResponse {
  total: number;
  hq: number;
  /** 내 학과와 복수전공이 올린 수. 학과를 고르지 않았으면 null */
  mine: { departments: string[]; total: number } | null;
  /** 내 학과와 복수전공의 단과대학. 학과를 고르지 않았으면 null */
  my_college: { colleges: string[]; total: number } | null;
  colleges: { college: string; total: number; departments: NoticeSourceDepartment[] }[];
}

export type SuggestKind = "word" | "department" | "question" | "notice";

/** 자동 완성 한 줄. department는 그 학과가 올린 목록, question과 notice는 id로 바로 연다. */
export interface SuggestItem {
  text: string;
  kind: SuggestKind;
  id?: string;
}

export interface SuggestResponse {
  items: SuggestItem[];
}

export interface FeedResponse extends Corrected {
  total: number;
  sort: string;
  scope: NoticeScope;
  has_real_data: boolean;
  items: NoticeSummary[];
}

export interface StudentProfile {
  id: string;
  nickname: string;
  auth_mode: "kakao" | "local" | "guest";
  is_kakao_linked: boolean;
  college: string;
  department: string;
  /** 복수전공·부전공 학과. 없으면 빈 글자다. */
  second_department: string;
  second_college: string;
  enrollment: "" | "enrolled" | "leave";
  grade: number;
  purposes: string[];
  is_onboarded: boolean;
  /** 지금 약관에 동의했는가. 배포 전 응답에는 없다 */
  terms_agreed?: boolean;
}

export interface MetaResponse {
  name: string;
  sha: string;
  env: string;
  public_base_url: string;
  kakao_configured: boolean;
  kakao_redirect_uri: string;
  last_sync: {
    source: string;
    status: string;
    summary: string;
    created_at: string;
  };
  colleges: Record<string, string[]>;
  /** 학부 안의 세부전공. 전공 이름으로 찾을 때 쓴다 */
  tracks: Record<string, string[]>;
  second_majors: { label: string; groups: Record<string, string[]> }[];
  purposes: { id: string; label: string }[];
}

/** 일정에 등록한 마감 하나 */
export interface SavedDeadline {
  label: string;
  starts_at?: string;
  ends_at: string;
  state?: BookmarkState;
  /** 끝낸 때. 끝낸 마감은 일정 창에서 풀 수 없고, 빼고 저장해도 서버가 남긴다 */
  done_at?: string;
}

export interface BookmarkRecord {
  student_id: string;
  notice_id: string;
  /** 다른 게시판에 옮겨 올린 같은 공지의 번호. 배포 전 응답에는 없다 */
  copy_ids?: string[];
  /** 일정에 등록한 마감이 하나라도 있는가. 찜만 했으면 거짓이다. 배포 전 응답에는 없다 */
  is_registered?: boolean;
  /** 등록한 마감 가운데 다음 것. 찜만 했으면 `selected_ends_at`이 빈 글자다 */
  selected_deadline_label: string;
  /** 서버가 지우며 준 기록과 예전 응답에는 없다 */
  selected_starts_at?: string;
  selected_ends_at: string;
  /** 일정에 등록한 마감 모두. 이른 차례이고, 찜만 했으면 비어 있다. 앞서 저장해 둔 응답에는 없다 */
  deadlines?: SavedDeadline[];
  memo: string;
  created_at: string;
  /** 맨 앞에 등록한 마감을 끝낸 때. 끝내지 않았으면 빈 글자. */
  applied_at: string;
  /** open 신청할 수 있음 · undated 마감 미정 · applied 신청을 끝냄 · past 마감이 지남 */
  state: BookmarkState;
  notice: NoticeSummary;
}

export type BookmarkState = "open" | "undated" | "applied" | "past";

export interface CalendarResponse {
  saved_deadlines: {
    notice_id: string;
    title: string;
    label: string;
    date: string;
    ends_at: string;
    purpose: string;
  }[];
  academic_events: {
    start: string;
    end: string;
    title: string;
    guide?: GuideRef | null;
  }[];
  holidays: { date: string; name: string }[];
}

export interface MealCorner {
  name: string;
  price: string;
  operating_time: string;
  items: string[];
  status: "open" | "upcoming" | "ended" | "scheduled";
}

export interface DailyMenu {
  date: string;
  weekday: string;
  note: string;
  corners: MealCorner[];
  /** 그날 쉬는 끼니와 까닭. 열쇠는 MealRow.name과 같다. `{"천원의 아침밥": "2026년 … 운영 종료"}` */
  closed: Record<string, string>;
}

/** 표의 줄 하나. 그 주에 식단이 없어도 가장 최근 표에 있던 끼니를 준다. */
export interface MealRow {
  name: string;
  price: string;
  time: string;
}

export interface MealsResponse {
  location: string;
  today: string;
  /** 보고 있는 주의 월요일 */
  week: string;
  /** `2026년 12월 셋째 주` */
  label: string;
  /** `12.14 ~ 12.18` */
  range: string;
  /** 식단이 있는 앞뒤 주의 월요일. 없으면 빈 글자. 이번 주로는 늘 돌아올 수 있다. */
  prev: string;
  next: string;
  this_week: string;
  /** 학교가 식단표에 적은 알림. `2026년도 2학기 급식 종료`. 없으면 빈 글자. */
  notice: string;
  updated_at: string;
  /** 이른 끼니부터. 식단을 한 번도 받지 못했으면 비어 있다. */
  rows: MealRow[];
  /** 늘 월~금 다섯 날. 식단이 없는 날은 corners가 비어 있다. */
  days: DailyMenu[];
}

export interface PastNoticeItem {
  id: string;
  title: string;
  department: string;
  source_url: string;
  posted_at: string;
  ends_at: string;
  benefit_text: string;
}

export interface PastNoticesResponse extends Corrected {
  items: PastNoticeItem[];
  total: number;
  page: number;
  pages: number;
}

export interface RelatedNoticesResponse {
  similar: NoticeSummary[];
  same_source: NoticeSummary[];
  past?: PastNoticeItem[];
}

export type UpcomingNoticeKind = "fixed" | "usual";

export interface UpcomingNoticeItem {
  id: string;
  name: string;
  department: string;
  kind: UpcomingNoticeKind;
  starts_on: string;
  ends_on: string;
  when: string;
  years: number[];
  last_posted_at: string;
  last_ends_at: string;
  last_benefit_text: string;
  source_url: string;
  /** 해마다 하나씩, 가까운 해가 앞. 앞서 저장해 둔 목록에는 없을 수 있다 */
  history?: PastNoticeItem[];
  purpose: string;
}

export interface UpcomingNoticesResponse {
  items: UpcomingNoticeItem[];
}

export interface UpcomingWatchesResponse {
  ids: string[];
}

export interface GuidePeriod {
  /** 여는 시각까지. 시각이 없으면 `starts_on`과 같다 */
  starts_at: string;
  /** 누구의 날인지, 무엇의 날인지. `추가 신청`, `2차` */
  note: string;
  /** 단과대학마다 날이 갈릴 때 남은 날들. 비어 있으면 하나다 */
  parts: { name: string; starts_at: string; ends_at: string }[];
  starts_on: string;
  ends_at: string;
  notice_id: string;
  deadline: string;
}

/** 단계를 알린 공지. 이번 학기의 것이거나 지난 해의 것이다. */
export interface TermPosting {
  id: string;
  title: string;
  posted_at: string;
  source_url: string;
  /** `2026년 1학기` */
  term: string;
}

/** 이번 학기 할 일의 단계 하나 */
export interface TermStep {
  title: string;
  when: GuidePeriod | null;
  when_text: string;
  klas: string;
  url: string;
  /** 끝낸 때. 끝내지 않았으면 빈 글자 */
  done_at: string;
  /** 일정에 등록했는데 끝냈다고 적지 않은 채 지난 마감. 없으면 빈 글자 */
  ended_at: string;
  /** 등록한 마감이 원문에서 바뀌었다. 배포 전 응답에는 없다 */
  is_edited?: boolean;
  /** 따로 올라오는 공지를 기다린다. 아직 할 수 있는 것이 없다 */
  waits: boolean;
  /** 이번 학기에 올라온 그 공지 */
  news: TermPosting | null;
  /** 기다리는 동안 보이는 지난 해의 공지. 가까운 해가 앞이다 */
  past: TermPosting[];
}

/** 기다리는 일의 알림. save는 그 공지의 마감을 찜하고, watch는 공지가 올라오면 알린다. */
export type TermBell =
  | {
      kind: "save";
      notice: NoticeSummary;
      /** 단과대학마다 날이 갈려 있으면 비어 온다. 학생이 고른다 */
      deadline: { label: string; starts_at: string; ends_at: string } | null;
    }
  | { kind: "watch"; id: string };

export interface TermTask {
  key: string;
  /** guide 가이드의 상황 · notice 찜한 공지 · coming 알림을 켠 예정 공지 */
  kind: "guide" | "notice" | "coming";
  standing: "now" | "waiting" | "finished";
  title: string;
  mascot: string;
  steps: TermStep[];
  /** 지금 단계의 자리. 모두 끝냈으면 -1 */
  current: number;
  /** 등록한 신청 마감이 지났는데 했는지 모른다(14일 동안). 지금 단계의 `ended_at`이 그 마감이다 */
  needs_answer: boolean;
  /** 학생이 등록했거나 시작한 일. 거짓이면 누구에게나 보이는 일(등록금 납부)이다 */
  is_mine: boolean;
  /** 공지를 찜하지 않고 가이드에서 알림을 켰다 */
  is_followed?: boolean;
  /** 날짜를 아는 다음 단계의 날 */
  next: GuidePeriod | null;
  notice: NoticeSummary | null;
  /** 이 일에 마감을 등록한 공지 */
  saved_ids: string[];
  bell: TermBell | null;
  coming: UpcomingNoticeItem | null;
}

export interface TermView {
  term: { id: string; title: string; ends_on: string };
  total: number;
  done: number;
  now: TermTask[];
  waiting: TermTask[];
  finished: TermTask[];
}

/** 학생이 알려 주는 틀린 곳 */
export type ReportKind = "deadline" | "benefit" | "eligibility" | "summary" | "other";

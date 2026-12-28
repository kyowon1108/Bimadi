import type {
  GuidePeriod,
  AnswerShape,
  AnswerShapeCase,
  AnswerShapeStep,
  GuideFactRow,
  GuideFactsFigure,
  GuideFigureData,
  GuideRef,
  GuideScaleFigure,
  GuideScaleRow,
  GuideTableFigure,
  NoticeSummary,
  QuestionGuide,
  QuestionOffice,
  QuestionRow,
  RichSegment,
} from "@/shared/api/types";

export type { GuidePeriod };

export type {
  AnswerShape,
  AnswerShapeCase,
  AnswerShapeStep,
  GuideFactRow,
  GuideFactsFigure,
  GuideFigureData,
  GuideRef,
  GuideScaleFigure,
  GuideScaleRow,
  GuideTableFigure,
  QuestionGuide,
  QuestionOffice,
  RichSegment,
};

export type Guide = GuideRef;
export type Figure = GuideFigureData;

export type Period = GuidePeriod;

export interface GuideAction {
  label: string;
  url: string;
}

export interface GuideStep {
  title: string;
  text: RichSegment[];
  when: GuidePeriod | null;
  when_text: string;
  klas: string;
  url: string;
  question: string;
  guide: GuideRef | null;
}

export type Step = GuideStep;

/** 상황 단계와 답 화면 단계가 함께 쓰는 최소 형태 */
export interface GuideStepItem {
  title?: string;
  text: RichSegment[];
  when?: GuidePeriod | null;
  when_text?: string;
  klas?: string;
  url?: string;
  question?: string;
  guide?: GuideRef | null;
}

export interface GuideCase {
  if: string;
  then: RichSegment[];
  question: string;
}

/** 상황 예외와 답 화면 예외가 함께 쓰는 최소 형태 */
export interface GuideCaseItem {
  if: string;
  then: RichSegment[];
  question?: string;
}

export interface GuideSituation {
  id: string;
  tab: string;
  mascot: string;
  label: string;
  big: string;
  small: string;
  when: GuidePeriod | null;
  notice: NoticeSummary | null;
  action: GuideAction | null;
  /**
   * 신청이 끝나고 다음 공지만 기다리는 상황. `told`는 그 공지의 이름이다(`합격자 발표`).
   * 알림을 켜면 `key:학기`의 `step`을 끝냈다고 적는다. 아직 신청할 수 있거나 기다릴 공지가 없으면 없다
   */
  apply: { key: string; step: string; told: string } | null;
  figure: GuideFigureData | null;
  steps: GuideStep[];
  /** 날짜 카드와 단추 바로 아래에 둘, 돌이킬 수 없는 주의 */
  first_warn?: RichSegment[][];
  warn: RichSegment[][];
  cases: GuideCase[];
  questions: QuestionRow[];
  office: QuestionOffice | null;
  /** 주제의 공지와 예정 공지 가운데 이 상황에 보일 것 */
  notice_ids: string[];
  coming_ids: string[];
}

export type Situation = GuideSituation;

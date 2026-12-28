import type { DeadlineItem, NoticeSummary, UpcomingNoticeItem } from "@/shared/api/types";
import type { GuidePeriod } from "@/features/guide/types";

export function deadline(endsAt: string, startsAt: string | null = null, label = "신청"): DeadlineItem {
  return {
    label,
    kind: "apply",
    kind_label: "신청마감",
    is_actionable: true,
    starts_at: startsAt,
    ends_at: endsAt,
    is_dept_priority: false,
    evidence_quote: "",
    from_image: false,
  };
}

export function notice(over: Partial<NoticeSummary> = {}): NoticeSummary {
  return {
    id: "n1",
    source_board: "kw-notice",
    board_label: "일반",
    department: "학생복지팀",
    college: "",
    title: "시험용 공지",
    summary: "",
    source_url: "",
    posted_at: "2026-12-01",
    purpose: "money",
    purpose_label: "장학금",
    benefit_text: "",
    primary_deadline: null,
    dday: null,
    deadline_count: 0,
    open_deadline_count: 0,
    open_deadlines: [],
    eligibility_text: "",
    cover_image_url: "",
    is_poster: false,
    is_closed: false,
    match_reason: "",
    match_kind: "",
    from_my_department: false,
    bookmarked: false,
    analysis_source: "anthropic",
    ...over,
  };
}

/** 마감 하나가 열려 있는 공지. `dday`는 서버가 예전에 센 값이라 일부러 따로 받는다. */
export function due(endsAt: string, over: Partial<NoticeSummary> = {}): NoticeSummary {
  return notice({ primary_deadline: deadline(endsAt), dday: 0, deadline_count: 1, open_deadline_count: 1, ...over });
}

export function upcoming(over: Partial<UpcomingNoticeItem> = {}): UpcomingNoticeItem {
  return {
    id: "u1",
    name: "시험용 예정 공지",
    department: "학생복지팀",
    kind: "usual",
    starts_on: "2027-01-07",
    ends_on: "",
    when: "1월 초순",
    years: [2026],
    last_posted_at: "2026-01-07",
    last_ends_at: "",
    last_benefit_text: "",
    source_url: "",
    purpose: "money",
    ...over,
  };
}

export function period(over: Partial<GuidePeriod> = {}): GuidePeriod {
  const startsAt = over.starts_at ?? "";
  return {
    starts_at: startsAt,
    starts_on: startsAt.slice(0, 10),
    ends_at: "",
    notice_id: "53891",
    deadline: "",
    note: "",
    parts: [],
    ...over,
  };
}

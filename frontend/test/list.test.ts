import assert from "node:assert/strict";
import { test } from "node:test";
import { buildListHref, buildSourceMaps, upcomingMatchesFilters } from "@/app/list/listParams";
import type { NoticeSourcesResponse, UpcomingNoticeItem } from "@/shared/api/types";
import { LIST_PURPOSES, PURPOSES } from "@/shared/lib/purposes";

function upcomingItem(overrides: Partial<UpcomingNoticeItem> = {}): UpcomingNoticeItem {
  return {
    id: "u1",
    name: "문주장학재단 장학생 선발",
    department: "학생복지팀",
    kind: "usual",
    starts_on: "2027-01-15",
    ends_on: "",
    when: "1월 중순",
    years: [2024, 2025, 2026],
    last_posted_at: "2026-01-15",
    last_ends_at: "2026-01-25",
    last_benefit_text: "200만원",
    source_url: "https://www.kw.ac.kr/1",
    purpose: "money",
    ...overrides,
  };
}

test("life category is only in list purposes and not in profile interest purposes", () => {
  assert.equal(
    PURPOSES.some((p) => String(p.id) === "life"),
    false,
  );
  assert.deepEqual(LIST_PURPOSES[LIST_PURPOSES.length - 1], { id: "life", label: "생활" });
});

test("department sheet map omits zero counts while keeping zero-notice departments selectable", () => {
  const sources: NoticeSourcesResponse = {
    total: 5,
    hq: 2,
    mine: { departments: ["화학공학과"], total: 0 },
    my_college: { colleges: ["공과대학"], total: 0 },
    colleges: [
      {
        college: "공과대학",
        total: 0,
        departments: [
          { name: "화학공학과", total: 0 },
          { name: "건축공학과", total: 0 },
        ],
      },
      {
        college: "전자정보공과대학",
        total: 3,
        departments: [
          { name: "전기공학과", total: 3 },
          { name: "전자공학과", total: 0 },
        ],
      },
    ],
  };

  const { colleges, counts } = buildSourceMaps(sources);
  assert.deepEqual(colleges["공과대학"], ["화학공학과", "건축공학과"]);
  assert.deepEqual(colleges["전자정보공과대학"], ["전기공학과", "전자공학과"]);
  assert.equal("공과대학" in counts, false);
  assert.equal("화학공학과" in counts, false);
  assert.equal("전자공학과" in counts, false);
  assert.equal(counts["전자정보공과대학"], 3);
  assert.equal(counts["전기공학과"], 3);
});

test("list href combines purpose and upcoming view while preserving plain upcoming url", () => {
  assert.equal(
    buildListHref({
      purpose: "all",
      sort: "deadline",
      scope: "all",
      department: "",
      upcoming: true,
    }),
    "/list/?view=upcoming",
  );

  assert.equal(
    buildListHref({
      purpose: "money",
      sort: "deadline",
      scope: "all",
      department: "",
      upcoming: true,
    }),
    "/list/?purpose=money&view=upcoming",
  );
});

test("upcoming items match purpose and source filters together", () => {
  const scholar = upcomingItem();
  const dorm = upcomingItem({
    id: "u2",
    name: "행복기숙사 입사자 모집",
    department: "빛솔재",
    purpose: "life",
  });
  const exchange = upcomingItem({
    id: "u3",
    name: "교환학생 파견 모집",
    department: "글로벌전략팀",
    purpose: "global",
  });

  assert.equal(
    upcomingMatchesFilters(scholar, { purpose: "money", scope: "all", department: "" }),
    true,
  );
  assert.equal(
    upcomingMatchesFilters(dorm, { purpose: "money", scope: "all", department: "" }),
    false,
  );
  assert.equal(
    upcomingMatchesFilters(dorm, { purpose: "life", scope: "all", department: "" }),
    true,
  );
  assert.equal(
    upcomingMatchesFilters(exchange, {
      purpose: "global",
      scope: "hq",
      department: "",
      colleges: { 공과대학: ["화학공학과"] },
    }),
    true,
  );
});

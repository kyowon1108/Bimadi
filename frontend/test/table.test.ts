import assert from "node:assert/strict";
import { test } from "node:test";
import { resolveBodyBlocks } from "@/features/notices/body/bodyLinks";
import { analyzeTable } from "@/features/notices/body/bodyTableData";
import type { NoticeBody, NoticeBodyCell } from "@/shared/api/types";

function resolveTable(rows: NoticeBodyCell[][], links: NoticeBody["links"] = []) {
  const blocks = resolveBodyBlocks({ blocks: [{ rows }], links });
  const first = blocks[0];
  assert.equal(first?.kind, "table");
  return analyzeTable(first.rows);
}

test("3열 이상이고 긴 칸이 있는 표는 줄마다 머리 칸 이름과 값으로 묶는다", () => {
  const analyzed = resolveTable([
    [
      { text: "내용", head: true },
      { text: "일정", head: true },
      { text: "비고", head: true },
    ],
    [
      { text: "사전 신고" },
      { text: "12월 18일 17시까지" },
      { text: "참여자 사전 신고 제출서류 목록과 신청서, 동의서를 묶어 온라인 시스템에 제출합니다." },
    ],
    [
      { text: "결과 보고" },
      { text: "2월 28일까지" },
      { text: "주간보고서와 결과보고서를 작성해 기한 안에 최종 제출합니다." },
    ],
  ]);

  assert.equal(analyzed.kind, "grid");
  assert.equal(analyzed.totalCols, 3);
  assert.equal(analyzed.stackedRows.length, 2);
  assert.deepEqual(
    analyzed.stackedRows[0].fields.map((f) => [f.header, f.cells.map((c) => c.text)]),
    [
      ["내용", ["사전 신고"]],
      ["일정", ["12월 18일 17시까지"]],
      ["비고", ["참여자 사전 신고 제출서류 목록과 신청서, 동의서를 묶어 온라인 시스템에 제출합니다."]],
    ],
  );
});

test("짧은 칸만 있는 다열 표는 그대로 격자 표로 둔다", () => {
  const analyzed = resolveTable([
    [
      { text: "구분", head: true },
      { text: "최소 학점", head: true },
      { text: "최대 학점", head: true },
    ],
    [{ text: "2016학번까지" }, { text: "12학점" }, { text: "21학점" }],
    [{ text: "2017학번부터" }, { text: "12학점" }, { text: "19학점" }],
  ]);

  assert.equal(analyzed.kind, "grid");
  assert.equal(analyzed.stackedRows.length, 0);
});

test("2열 키-값 표는 기존 kv 분석을 그대로 유지한다", () => {
  const analyzed = resolveTable([
    [
      { text: "과정 1", head: true },
      { text: "리눅스 기초 과정", head: true },
    ],
    [
      { text: "과정 내용" },
      { text: "명령어와 가상머신 실습을 통해 실무 역량을 키우고 국제자격증 취득을 대비하는 과정" },
    ],
  ]);

  assert.equal(analyzed.kind, "kv");
  assert.equal(analyzed.stackedRows.length, 0);
});

test("rowspan이 걸린 넓은 표에서 값이 빠지거나 다른 열에 붙지 않는다", () => {
  const analyzed = resolveTable([
    [
      { text: "교과목명", head: true },
      { text: "실습기간", head: true },
      { text: "학점", head: true },
      { text: "유의사항", head: true },
    ],
    [
      { text: "현장실습", rows: 2 },
      { text: "1개월 이상(출석 20일 이상)" },
      { text: "3학점" },
      { text: "하루 8시간, 주 40시간 기준으로 주말과 공휴일을 빼고 연속으로 진행합니다.", rows: 2 },
    ],
    [{ text: "2개월 이상(출석 40일 이상)" }, { text: "6학점" }],
  ]);

  assert.equal(analyzed.stackedRows.length, 2);
  assert.deepEqual(
    analyzed.stackedRows[1].fields.map((f) => [f.header, f.cells.map((c) => c.text)]),
    [
      ["교과목명", ["현장실습"]],
      ["실습기간", ["2개월 이상(출석 40일 이상)"]],
      ["학점", ["6학점"]],
      ["유의사항", ["하루 8시간, 주 40시간 기준으로 주말과 공휴일을 빼고 연속으로 진행합니다."]],
    ],
  );
});

test("같은 주제의 차시만 나뉜 rowspan 표는 긴 설명을 되풀이하지 않고 차시를 한데 묶는다", () => {
  const longTopic =
    "- 웹 서비스의 구조와 역할 이해\n- 요구사항 정리와 명세 작성 실습\n- 화면 구현과 자동 배포 실습";
  const sharedEnv = "[수업환경]\nGitHub\nVercel\nSupabase";
  const analyzed = resolveTable([
    [
      { text: "학습주제", head: true },
      { text: "차시", head: true },
      { text: "학습내용", head: true },
      { text: "비고", head: true },
    ],
    [
      { text: "1. 웹 개발의 이해", rows: 3 },
      { text: "1차시" },
      { text: longTopic, rows: 3 },
      { text: sharedEnv, rows: 6 },
    ],
    [{ text: "2차시" }],
    [{ text: "3차시" }],
    [
      { text: "2. 데이터베이스 연동", rows: 3 },
      { text: "4차시" },
      { text: "- 테이블 설계와 인증 연동 실습\n- 외부 인터페이스 호출과 검증 실습", rows: 3 },
    ],
    [{ text: "5차시" }],
    [{ text: "6차시" }],
  ]);

  assert.equal(analyzed.stackedRows.length, 2);
  assert.deepEqual(
    analyzed.stackedRows[0].fields.map((f) => [f.header, f.cells.map((c) => c.text)]),
    [
      ["학습주제", ["1. 웹 개발의 이해"]],
      ["차시", ["1차시", "2차시", "3차시"]],
      ["학습내용", [longTopic]],
      ["비고", [sharedEnv]],
    ],
  );
  assert.deepEqual(
    analyzed.stackedRows[1].fields.map((f) => [f.header, f.cells.map((c) => c.text)]),
    [
      ["학습주제", ["2. 데이터베이스 연동"]],
      ["차시", ["4차시", "5차시", "6차시"]],
      ["학습내용", ["- 테이블 설계와 인증 연동 실습\n- 외부 인터페이스 호출과 검증 실습"]],
      ["비고", [sharedEnv]],
    ],
  );
});

test("머리글과 본문에 colspan이 있어도 열 이름이 어긋나거나 값이 중복되지 않는다", () => {
  const analyzed = resolveTable(
    [
      [
        { text: "구분", rows: 2, head: true },
        { text: "접수 일정", cols: 2, head: true },
        { text: "안내", rows: 2, head: true },
      ],
      [
        { text: "시작", head: true },
        { text: "마감", head: true },
      ],
      [
        { text: "사전 접수" },
        { text: "3월 2일 09:00" },
        { text: "3월 8일 17:00" },
        { text: "온라인 시스템에서 신청서를 작성하고 증빙 서류를 함께 올립니다. https://apply.kw.ac.kr/form" },
      ],
      [
        { text: "현장 확인" },
        { text: "별도 공지 후 추후 확정", cols: 2 },
        { text: "대상자에게 개별 안내합니다." },
      ],
      [{ text: "모든 서류는 마감 시각 전까지 도착해야 인정됩니다.", cols: 4 }],
    ],
    [
      {
        text: "https://apply.kw.ac.kr/form",
        url: "https://apply.kw.ac.kr/form",
        block: 0,
        row: 2,
        col: 3,
        nth: 0,
      },
    ],
  );

  assert.equal(analyzed.stackedRows.length, 3);
  assert.deepEqual(
    analyzed.stackedRows[0].fields.map((f) => f.header),
    ["구분", "접수 일정 시작", "접수 일정 마감", "안내"],
  );
  assert.equal(
    analyzed.stackedRows[0].fields[3].cells[0].spans[0]?.href,
    "https://apply.kw.ac.kr/form",
  );
  assert.deepEqual(
    analyzed.stackedRows[1].fields.map((f) => [f.header, f.cells.map((c) => c.text)]),
    [
      ["구분", ["현장 확인"]],
      ["접수 일정 시작, 접수 일정 마감", ["별도 공지 후 추후 확정"]],
      ["안내", ["대상자에게 개별 안내합니다."]],
    ],
  );
  assert.equal(analyzed.stackedRows[2].fields.length, 1);
  assert.equal(analyzed.stackedRows[2].fields[0].fullRow, true);
  assert.equal(
    analyzed.stackedRows[2].fields[0].cells[0].text,
    "모든 서류는 마감 시각 전까지 도착해야 인정됩니다.",
  );
});

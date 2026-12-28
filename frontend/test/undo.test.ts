// 찜 빼기와 일정 수정의 되돌리기. 서버에 적혀 있던 기록으로 되돌린다
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { test } from "node:test";
import type { QueryClient } from "@tanstack/react-query";
import type { SaveNoticeVars } from "@/features/notices/saveCache";
import type { SavedChoice } from "@/features/notices/useRemoveSaved";
import { notice } from "./helpers";

type Save = (vars: SaveNoticeVars) => Promise<unknown>;
type Toast = (text: string, options: { action: { onClick: () => void } }) => void;

const stage: { save: Save; toast: Toast; api: Record<string, unknown> } = {
  save: async () => null,
  toast: () => {},
  api: {},
};
Object.assign(globalThis, { stage });

// React 없이 훅의 일만 본다. 저장과 알림 줄은 시험이 대신한다
const STUBS: Record<string, string> = {
  react: "export const useCallback = (run) => run;",
  "@tanstack/react-query":
    "export const useQueryClient = () => ({ getQueryData: () => undefined, invalidateQueries: async () => {} });",
  "@/shared/api/client": "export class ApiError extends Error {} export const api = stage.api;",
  "@/shared/ui/Toast": "export const useToast = () => (...said) => stage.toast(...said);",
  "./saveQueue": "export const watchNotice = () => ({ count() {}, isLast: () => true });",
  "./useSaveNotice": "export const useSaveNotice = () => ({ mutateAsync: (vars) => stage.save(vars) });",
};
registerHooks({
  resolve(specifier, context, next) {
    const stub = STUBS[specifier];
    if (stub === undefined) return next(specifier, context);
    return { url: `data:text/javascript,${encodeURIComponent(stub)}`, shortCircuit: true };
  },
});

const { pickedOf, useRemoveSaved } = await import("@/features/notices/useRemoveSaved");
const { sendSave } = await import("@/features/notices/saveTransport");

const picked = (endsAt: string): SavedChoice => ({
  selected_deadline_label: "신청",
  selected_starts_at: "",
  selected_ends_at: endsAt,
  deadlines: [{ label: "신청", starts_at: "", ends_at: endsAt, done_at: "" }],
  applied_at: "",
});

test("undo restores what the server had stored, not the day on the screen", async () => {
  const sent: SaveNoticeVars[] = [];
  let undo = () => {};
  stage.toast = (_, { action }) => {
    undo = action.onClick;
  };
  const restored = new Promise<void>((resolve) => {
    stage.save = async (vars) => {
      sent.push(vars);
      if (vars.remove) return picked("2027-01-09T18:00");
      resolve();
      return null;
    };
  });
  // 공지의 마감이 1월 7일로 바뀌어 화면에는 그날이 보인다. 등록한 날은 아직 9일이다
  await useRemoveSaved()(notice(), picked("2027-01-07T18:00"));
  undo();
  await restored;
  assert.deepEqual(
    sent.map((vars) => vars.deadlines?.map((d) => d.ends_at)),
    [undefined, ["2027-01-09T18:00"]],
  );
});

test("saving gives back what was stored before, so an edit can be undone", async () => {
  stage.api.addBookmark = async () => ({ bookmark: {}, before: picked("2027-01-09T18:00") });
  const qc = { getQueryData: () => ({ student: { terms_agreed: true } }) } as unknown as QueryClient;
  const before = await sendSave(qc, { noticeId: "n1", deadlines: [] }, () => 0, () => true);
  assert.deepEqual(pickedOf(before as SavedChoice | null)?.map((d) => d.ends_at), ["2027-01-09T18:00"]);
});

import type { QueryClient } from "@tanstack/react-query";
import { ApiError, api, type PickedDeadline, type StoredRecord } from "@/shared/api/client";
import type { StudentProfile } from "@/shared/api/types";
import { agreeBeforeStoring } from "@/features/terms/agreement";
import type { ChosenDeadline, MeResponse, SaveNoticeVars } from "./saveCache";

const inFlightEnsure = new WeakMap<QueryClient, Promise<StudentProfile>>();

/** 저장 도중 로그아웃하거나 내 정보를 지웠다. 알리지 않고 멈춘다. */
class AbandonedSave extends Error {}

export function clearInFlightEnsure(qc: QueryClient) {
  inFlightEnsure.delete(qc);
}

async function rememberStudent(qc: QueryClient, me: MeResponse) {
  await qc.cancelQueries({ queryKey: ["me"] });
  qc.setQueryData<MeResponse>(["me"], me);
}

/** 손님이라고 기억하고 있으면 다른 창에서 정보를 넣었을 수 있어 서버에 다시 묻는다. */
async function currentStudent(qc: QueryClient, getEpoch: () => number): Promise<StudentProfile | null> {
  const cached = qc.getQueryData<MeResponse>(["me"]);
  if (cached?.student) return cached.student;
  const epoch = getEpoch();
  const me = await api.getMe();
  if (getEpoch() !== epoch) throw new AbandonedSave();
  if (me.student) await rememberStudent(qc, me);
  return me.student;
}

export function hasAgreedInCache(qc: QueryClient): boolean {
  const cached = qc.getQueryData<MeResponse>(["me"]);
  return Boolean(cached?.student && cached.student.terms_agreed !== false);
}

/** 처음 온 학생은 약관에 동의하면 이 기기용 임시 계정을 만든다. 동시에 불러도 가입 요청은 한 번만 간다. */
export async function ensureStudent(
  qc: QueryClient,
  getEpoch: () => number,
  onAgreed?: () => void,
): Promise<StudentProfile> {
  const cached = qc.getQueryData<MeResponse>(["me"]);
  if (cached?.student && cached.student.terms_agreed !== false) {
    onAgreed?.();
    return cached.student;
  }

  const existing = inFlightEnsure.get(qc);
  if (existing) {
    const student = await existing;
    onAgreed?.();
    return student;
  }

  const epoch = getEpoch();
  let notifyAgreed = onAgreed;
  const fireAgreed = () => {
    const fn = notifyAgreed;
    notifyAgreed = undefined;
    fn?.();
  };
  const promise = (async () => {
    const known = await currentStudent(qc, getEpoch);
    const agreed = await agreeBeforeStoring(qc, known);
    if (getEpoch() !== epoch) throw new AbandonedSave();
    fireAgreed();
    if (known) return qc.getQueryData<MeResponse>(["me"])?.student ?? known;
    const { student } = await api.quickStart({
      nickname: "광운 학우",
      department: "",
      grade: 0,
      purposes: [],
      agreed_terms: agreed,
    });
    if (getEpoch() !== epoch) throw new AbandonedSave();
    await rememberStudent(qc, { authenticated: true, student });
    return student;
  })();

  inFlightEnsure.set(qc, promise);
  const done = () => {
    if (inFlightEnsure.get(qc) === promise) inFlightEnsure.delete(qc);
  };
  promise.then(done, done);
  return promise;
}

function toPicked(d: ChosenDeadline): PickedDeadline {
  return { label: d.label, ends_at: d.ends_at, ...(d.done_at ? { done_at: d.done_at } : {}) };
}

/** 서버에 한 번 보낸다. 다른 창에서 계정이 지워졌으면(401) 새로 만들어 한 번만 더 보낸다. 되돌릴 때 쓰게 그 앞에 적혀 있던 찜을 준다. */
export async function sendSave(
  qc: QueryClient,
  vars: SaveNoticeVars,
  getEpoch: () => number,
  isCurrent: () => boolean,
): Promise<StoredRecord | null> {
  const send = async (): Promise<StoredRecord | null> => {
    if (vars.remove) {
      if (!(await currentStudent(qc, getEpoch))) return null;
      if (!isCurrent()) throw new AbandonedSave();
      return (await api.removeBookmark(vars.noticeId)).bookmark ?? null;
    }
    await ensureStudent(qc, getEpoch);
    if (!isCurrent()) throw new AbandonedSave();
    const saved = await api.addBookmark({
      notice_id: vars.noticeId,
      ...(vars.deadlines ? { deadlines: vars.deadlines.map(toPicked) } : {}),
    });
    return saved.before ?? null;
  };
  if (!isCurrent()) throw new AbandonedSave();
  try {
    return await send();
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401) || !isCurrent()) throw err;
    await rememberStudent(qc, { authenticated: false, student: null });
    return send();
  }
}

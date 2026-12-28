import type { ScheduleGroup } from "./scheduleGroups";

/** 이름에 적힌 학년과 단과대학 */
interface Who {
  grades: ReadonlySet<number>;
  colleges: readonly string[];
}

/** `가온대, 나래대 2~4학년(건축학과 5학년)`. 이 꼴로 끝까지 읽히는 이름만 견준다. */
const WHO =
  /^([^()\d]*?)\s*(?:(\d(?:\s*[~∼-]\s*\d|(?:\s*,\s*\d)*))\s*학년)?(?:\s*\(([^()]*)\))?$/;
/** 괄호 안에서 알아듣는 말. 다른 학과의 학년을 더하거나, 같은 학년을 풀어 쓴 것이다. */
const ONE_MORE_GRADE = /^[가-힣]+학과\s*(\d)학년$/;
const STATUSES = /^(?:신입생|재학생|복학생)(?:\s*,\s*(?:신입생|재학생|복학생))*$/;
const COLLEGE = /(대학|대)$/;
/** 단과대학의 이름이 아닌 말. 하나라도 섞이면 누구의 날인지 모르는 것으로 본다. */
const NOT_COLLEGE = /(생|자|인|반|간|원|사|입|업|외|학과|학부|전공|과목|학년)$|단과|전체|모든|소속|해당|개설|주관|신입|재학|복학|휴학|편입|전과|졸업|예정|이수|장애|외국|주간|야간|^(타|각|전|본|대학|대)(대학|대)?$/;

/** 끝까지 알아듣지 못한 이름이면 `null`이다. */
function readWho(whose: string): Who | null {
  const match = whose.match(WHO);
  if (!match) return null;
  const [, front, said, bracket] = match;

  const grades = new Set<number>();
  const numbers = (said?.match(/\d/g) ?? []).map(Number);
  if (said && /[~∼-]/.test(said)) for (let n = numbers[0]; n <= numbers[1]; n += 1) grades.add(n);
  else for (const n of numbers) grades.add(n);
  if (bracket) {
    const more = bracket.trim().match(ONE_MORE_GRADE);
    if (more && grades.size > 0) grades.add(Number(more[1]));
    else if (!STATUSES.test(bracket.trim())) return null;
  }

  const colleges = front ? front.split(/\s*,\s*/) : [];
  if (colleges.some((name) => !/^[가-힣]+$/.test(name) || NOT_COLLEGE.test(name))) return null;
  if (colleges.length > 0 && !COLLEGE.test(colleges[colleges.length - 1])) return null;
  return grades.size > 0 || colleges.length > 0 ? { grades, colleges } : null;
}

/** 두 날의 주인이 겹칠 수 없는가. `인사대`와 `인문사회과학대학`처럼 첫 글자가 같으면 같은 곳일 수 있다. */
function isApart(a: Who, b: Who): boolean {
  const gradesApart =
    a.grades.size > 0 && b.grades.size > 0 && ![...a.grades].some((grade) => b.grades.has(grade));
  const collegesApart =
    a.colleges.length > 0 &&
    b.colleges.length > 0 &&
    !a.colleges.some((x) => b.colleges.some((y) => x[0] === y[0]));
  return gradesApart || collegesApart;
}

/**
 * 등록한 일에서 남의 날만 뺀 묶음. 뺄 것이 없으면 `null`이다.
 * 같은 묶음에서 이름을 끝까지 알아듣고, 학년이나 단과대학이 등록한 날과 겹치지 않는 줄만 뺀다.
 * 내 날을 가리는 것이 남의 날 하나를 더 보이는 것보다 나쁘다. 다른 일은 모두 남긴다.
 * 등록한 날 가운데 지금 공지에 없는 것이 있으면 접지 않는다. 내 날이 바뀌었을 수 있다.
 */
export function foldOthersDays<T>(
  groups: readonly ScheduleGroup<T>[],
  isPicked: (item: T) => boolean,
  registeredCount: number,
): ScheduleGroup<T>[] | null {
  const picked = groups.flatMap((group) => group.lines).filter((line) => isPicked(line.item));
  if (picked.length < registeredCount) return null;
  let folded = false;
  const shown = groups.map((group) => {
    const mine = group.lines
      .filter((line) => isPicked(line.item))
      .map((line) => readWho(line.whose));
    // 등록한 날 가운데 누구의 날인지 모르는 것이 있으면 이 학생이 누구인지도 모른다
    if (mine.length === 0 || mine.includes(null)) return group;
    const lines = group.lines.filter((line) => {
      if (isPicked(line.item)) return true;
      const who = readWho(line.whose);
      return !who || !mine.every((me) => me && isApart(me, who));
    });
    folded ||= lines.length < group.lines.length;
    return { ...group, lines };
  });
  return folded ? shown : null;
}

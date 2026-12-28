import type { ThemeMode } from "@/shared/lib/theme";

/** 옛 주소의 화면(app/api/moving_routes.py)이 주소 뒤에 붙여 보낸 것. 서버로는 가지 않는다. */
export interface Luggage {
  theme: ThemeMode;
  /** 옛 주소에서 켠 알림의 기기 주소. 켜지 않았으면 비어 있다 */
  oldDevice: string;
}

const SURVEY_KEY = "bimadi-survey";
/** 옛 주소에서 넘어온 요청일 때만 서버가 화면에 넣는 표시(app/api/app_factory.py) */
const CAME_FROM_OLD = 'meta[name="bimadi-came-from-old"]';

/** 한 번 읽고 주소에서 지운다. 넘어온 것이 아니면 null. */
export function takeLuggage(): Luggage | null {
  const parts = new URLSearchParams(window.location.hash.slice(1));
  if (!parts.has("moved")) return null;
  // 다른 사이트가 같은 모양의 링크를 만들어 보낼 수 있다
  const cameFromOld = document.querySelector(CAME_FROM_OLD) !== null;
  window.history.replaceState(
    window.history.state,
    "",
    `${window.location.pathname}${window.location.search}`,
  );
  if (!cameFromOld) return null;
  try {
    if (parts.get("survey")) window.localStorage.setItem(SURVEY_KEY, "done");
  } catch {
    // 적어 두지 못하면 학과를 한 번 더 물을 뿐이다
  }
  const theme = parts.get("theme");
  const device = parts.get("alarm") ?? "";
  return {
    theme: theme === "dark" || theme === "light" ? theme : "system",
    oldDevice: device.startsWith("https://") ? device : "",
  };
}

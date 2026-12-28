export type ThemeMode = "system" | "light" | "dark";

const THEME_KEY = "bimadi-theme";

/** 고른 화면 테마. 저장소를 막아 둔 브라우저에서는 기기 설정을 따른다. */
export function readTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_KEY);
    return saved === "dark" || saved === "light" ? saved : "system";
  } catch {
    return "system";
  }
}

export function writeTheme(mode: ThemeMode): void {
  try {
    if (mode === "system") window.localStorage.removeItem(THEME_KEY);
    else window.localStorage.setItem(THEME_KEY, mode);
  } catch {
    // 적어 두지 못해도 지금 화면에는 적용된다
  }
}

/** KLAS 메뉴 경로(`대학생활 > 학적관리 > 휴복학 신청`)를 `›` 구분자로 바꾼다. */
export function formatKlasPath(rawPath: string | null | undefined, withRoot = false): string {
  const parts = (rawPath ?? "")
    .split(/\s*(?:>|›)\s*/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length === 0) return "";
  if (withRoot && parts[0]?.toUpperCase() !== "KLAS") {
    return ["KLAS", ...parts].join(" › ");
  }
  return parts.join(" › ");
}

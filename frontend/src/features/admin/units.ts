/** 값의 단위. 축, 범례, 표가 같은 모양으로 쓴다. */
export type Unit = "count" | "reqps" | "ms" | "mb" | "percent" | "cores";

const plain = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("ko-KR", { notation: "compact", maximumFractionDigits: 1 });

/** 읽을 만큼만 쓴다. 10부터는 정수, 그 아래는 `digits` 자리까지. 0이 아닌데 0으로 보일 값은 `<0.01`로 쓴다. */
function short(value: number, digits: number): string {
  if (value === 0) return "0";
  if (Math.abs(value) >= 10) return plain.format(value);
  const least = 10 ** -digits;
  if (Math.abs(value) < least) return `<${least}`;
  return String(Number(value.toFixed(Math.abs(value) >= 1 ? 1 : digits)));
}

export function formatValue(value: number | null | undefined, unit: Unit): string {
  if (value === null || value === undefined) return "—";
  switch (unit) {
    case "count":
      return value >= 100_000 ? compact.format(value) : short(value, 1);
    case "reqps":
      return `${short(value, 2)}/초`;
    case "ms":
      return value >= 1000 ? `${short(value / 1000, 1)}초` : `${short(value, 1)} ms`;
    case "mb":
      return value >= 1024 ? `${short(value / 1024, 1)} GB` : `${short(value, 1)} MB`;
    case "percent":
      return `${percent(value * 100)}%`;
    case "cores":
      return `${short(value, 2)}코어`;
  }
}

/** 소수 첫째 자리까지. 99.95%가 100%로 보이지 않게 끝을 올리지 않는다. */
function percent(value: number): string {
  if (value > 0 && value < 0.1) return "<0.1";
  return String(value > 99 ? Math.floor(value * 10) / 10 : Number(value.toFixed(1)));
}

/** 축의 글자. 자리가 좁아 단위를 짧게 쓰고, 작은 눈금끼리 같아 보이지 않게 유효숫자 둘을 남긴다. */
export function formatTick(value: number, unit: Unit): string {
  if (value === 0) return "0";
  const scaled = unit === "percent" ? value * 100 : value;
  if (Math.abs(scaled) < 10 && unit !== "mb") {
    const text = String(Number(scaled.toPrecision(2)));
    return unit === "percent" ? `${text}%` : unit === "ms" ? `${text} ms` : text;
  }
  return formatValue(value, unit).replace("/초", "").replace("코어", "");
}

/** 눈금의 맨 위. 넷으로 나눠도 깔끔한 수가 되게 올린다. */
export function niceTop(value: number): number {
  if (value <= 0) return 1;
  const unit = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 4, 6, 8, 10].find((n) => n * unit >= value * 0.999) ?? 10) * unit;
}

const CLOCK = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hourCycle: "h23",
  month: "numeric",
  day: "numeric",
  weekday: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

function partsOf(seconds: number) {
  const found: Partial<Record<Intl.DateTimeFormatPartTypes, string>> = {};
  for (const part of CLOCK.formatToParts(new Date(seconds * 1000))) found[part.type] = part.value;
  const { month = "", day = "", weekday = "", hour = "", minute = "", second = "" } = found;
  return { date: `${month}.${day}`, weekday, minute: `${hour}:${minute}`, time: `${hour}:${minute}:${second}` };
}

/** 18:43:05 */
export const formatClock = (seconds: number): string => partsOf(seconds).time;
/** 12.27 */
export const formatDate = (seconds: number): string => partsOf(seconds).date;
/** 18:43 */
export const formatMinute = (seconds: number): string => partsOf(seconds).minute;

/** 12.27 (일) 18:43 */
export function formatStamp(seconds: number): string {
  const { date, weekday, minute } = partsOf(seconds);
  return `${date} (${weekday}) ${minute}`;
}

/** 서버가 준 때(ISO)를 12.27 (일) 18:43으로. 때가 없으면 빈 글자다 */
export const formatIso = (iso: string): string => (iso ? formatStamp(Date.parse(iso) / 1000) : "");

/** 고른 동안. 하루 안이면 12.28 19:00~20:10, 넘으면 12.27 19:00 ~ 12.28 01:00 */
export function formatBetween(from: number, to: number): string {
  const [a, b] = [partsOf(from), partsOf(to)];
  return a.date === b.date ? `${a.date} ${a.minute}~${b.minute}` : `${a.date} ${a.minute} ~ ${b.date} ${b.minute}`;
}

/** 2일 3시간, 5시간 12분, 40초 */
export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}초`;
  if (s < 3600) return `${Math.floor(s / 60)}분`;
  const [big, small] = s < 86_400 ? [[3600, "시간"], [60, "분"]] as const : [[86_400, "일"], [3600, "시간"]] as const;
  const rest = Math.floor((s % big[0]) / small[0]);
  return `${Math.floor(s / big[0])}${big[1]}${rest ? ` ${rest}${small[1]}` : ""}`;
}

/** 얼마나 지났는지는 큰 단위 하나만 쓴다. 정확한 때는 formatStamp가 맡는다. */
export function formatAgo(at: number | null, now: number): string {
  return at === null ? "없음" : `${formatDuration(now - at).split(" ")[0]} 전`;
}

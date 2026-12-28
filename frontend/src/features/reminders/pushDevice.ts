import { ApiError, api } from "@/shared/api/client";
import { isInApp } from "./inApp";

/** 이 기기에서 알림을 받을 수 있는가. 아이폰은 홈 화면에 추가한 앱에서만, 카카오톡 같은 앱 안에서는 밖으로 나가야 된다. */
export type PushSupport = "ready" | "home-screen" | "in-app" | "blocked" | "none";

const WORKER = "/sw.js";

function isIos(): boolean {
  return (
    /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
  );
}

function isInstalled(): boolean {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    Boolean((navigator as Navigator & { standalone?: boolean }).standalone)
  );
}

export function pushSupport(): PushSupport {
  if (!isInstalled() && isInApp()) return "in-app";
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!able) return isIos() && !isInstalled() ? "home-screen" : "none";
  return Notification.permission === "denied" ? "blocked" : "ready";
}

function keyBytes(text: string): Uint8Array<ArrayBuffer> {
  const raw = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

async function currentSubscription(): Promise<PushSubscription | null> {
  if (!("serviceWorker" in navigator)) return null;
  const worker = await navigator.serviceWorker.getRegistration("/");
  return (await worker?.pushManager?.getSubscription()) ?? null;
}

/** 이 브라우저에 등록이 있는가. 서버에 묻지 않아 바로 안다. */
export async function isDeviceOn(): Promise<boolean> {
  return pushSupport() === "ready" && (await currentSubscription()) !== null;
}

/**
 * 등록이 지금 쓰는 사람의 것이 아니면 없앤다. 로그인이 만료된 뒤 다른 사람이 써도 앞사람의 알림이 오지 않게 한다.
 * 서버가 분명히 아니라고 할 때만 없앤다. 망이 끊겼거나 서버가 바쁘면 그대로 둔다. 없앴으면 true.
 */
export async function dropIfNotMine(): Promise<boolean> {
  const device = await currentSubscription();
  if (!device) return false;
  try {
    if ((await api.getPushStatus(device.endpoint)).on) return false;
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) return false;
  }
  return device.unsubscribe();
}

export class PushBlocked extends Error {}
export class PushDismissed extends Error {}

/** 허용을 물은 뒤 켠다. 누른 바로 그 순간에 물어야 하므로 가장 먼저 묻는다. */
export async function turnDeviceOn(ensureStudent: () => Promise<unknown>): Promise<void> {
  const permission = await Notification.requestPermission();
  if (permission === "denied") throw new PushBlocked();
  if (permission !== "granted") throw new PushDismissed();
  const [{ public_key }] = await Promise.all([
    api.getPushKey(),
    navigator.serviceWorker.register(WORKER),
    ensureStudent(),
  ]);
  const worker = await navigator.serviceWorker.ready;
  // 서버의 열쇠가 바뀌었으면 옛 등록이 남아 새로 등록되지 않는다
  await (await worker.pushManager.getSubscription())?.unsubscribe();
  const device = await worker.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(public_key),
  });
  const { endpoint, keys } = device.toJSON();
  try {
    await api.turnPushOn({
      endpoint: endpoint ?? "",
      keys: { p256dh: keys?.p256dh ?? "", auth: keys?.auth ?? "" },
    });
  } catch (error) {
    await device.unsubscribe();
    throw error;
  }
}

export async function turnDeviceOff(): Promise<void> {
  const device = await currentSubscription();
  if (!device) return;
  await api.turnPushOff(device.endpoint);
  await device.unsubscribe();
}

/** 로그아웃하거나 정보를 지울 때. 이 기기로 남의 알림이 오지 않게 브라우저의 등록을 없앤다. */
export async function forgetDevice(): Promise<void> {
  try {
    await (await currentSubscription())?.unsubscribe();
  } catch {
    // 등록이 없거나 막힌 브라우저다. 로그아웃을 막지 않는다
  }
}

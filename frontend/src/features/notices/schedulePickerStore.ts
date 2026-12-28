import { useSyncExternalStore } from "react";

export interface SchedulePickerRequest {
  seq: number;
  ownerId: string;
  noticeId: string;
  /** 방금 찜을 눌러 처음 등록으로 열었을 때 참이다. */
  initial: boolean;
  onClose?: () => void;
}

let activeRequest: SchedulePickerRequest | null = null;
/** 손님이 책갈피를 눌러 약관 동의 창이 떴을 때, 동의 직후 같은 창에서 이어서 열 공지 번호 */
let pendingAfterTermsNoticeId: string | null = null;
let nextSeq = 1;
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

export function subscribeSchedulePicker(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getSchedulePickerSnapshot(): SchedulePickerRequest | null {
  return activeRequest;
}

export function useSchedulePickerRequest(): SchedulePickerRequest | null {
  return useSyncExternalStore(subscribeSchedulePicker, getSchedulePickerSnapshot, () => null);
}

export function openSchedulePicker(options: {
  noticeId: string;
  ownerId?: string;
  initial?: boolean;
  onClose?: () => void;
}): void {
  if (!options.noticeId) return;
  if (
    activeRequest &&
    options.ownerId &&
    activeRequest.ownerId === options.ownerId &&
    activeRequest.noticeId === options.noticeId
  ) {
    activeRequest = { ...activeRequest, onClose: options.onClose };
    return;
  }
  activeRequest = {
    seq: nextSeq++,
    ownerId: options.ownerId ?? `imperative-${nextSeq}`,
    noticeId: options.noticeId,
    initial: Boolean(options.initial),
    onClose: options.onClose,
  };
  emit();
}

export function closeSchedulePicker(filter?: { ownerId?: string; noticeId?: string }): void {
  if (!activeRequest) return;
  if (filter?.ownerId && activeRequest.ownerId !== filter.ownerId) return;
  if (filter?.noticeId && activeRequest.noticeId !== filter.noticeId) return;
  const closing = activeRequest;
  activeRequest = null;
  emit();
  closing.onClose?.();
}

export function setPendingTermsScheduleNotice(noticeId: string | null): void {
  pendingAfterTermsNoticeId = noticeId;
}

export function takePendingTermsScheduleNotice(): string | null {
  const id = pendingAfterTermsNoticeId;
  pendingAfterTermsNoticeId = null;
  return id;
}

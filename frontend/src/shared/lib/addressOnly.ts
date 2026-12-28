import type { MouseEvent } from "react";

/**
 * 같은 화면에서 조건만 바뀔 때 주소만 바꾼다. 화면은 `useSearchParams`로 따라온다.
 * `router.replace`, `router.push`, `<Link>`는 받아 온 화면을 가끔 적용하지 않아 누른 것이 씹힌다.
 * `state`는 베껴서 넘긴다. Next가 받은 것에 자기 표시를 적어서, 같은 것을 두 번 넘기면 두 번째는 무시된다.
 */
export function replaceAddress(href: string, state: object | null = null): void {
  window.history.replaceState({ ...state }, "", href);
}

/** 뒤로 가면 앞의 조건으로 돌아가게 기록에 쌓는다. 빠르게 두 번 눌러도 한 번만 쌓는다. */
export function pushAddress(href: string, state: object | null = null): void {
  if (new URL(href, window.location.href).href === window.location.href) return;
  window.history.pushState({ ...state }, "", href);
}

/** 지금 주소의 조건. 방금 바꾼 것이 화면에 아직 안 왔어도 여기에는 있다. */
export function currentParams(): URLSearchParams {
  return new URLSearchParams(window.location.search);
}

/** 새 탭으로 열려는 누름은 브라우저에 맡긴다. */
export function isPlainClick(e: MouseEvent): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}

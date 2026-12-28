/** 두 번 빠르게 누르면 둘째 것은 막 나타난 단추나 창 바깥에 떨어진다. 이만큼은 그 자리의 누름을 받지 않는다. */
export const SETTLE_MS = 500;
const SAME_SPOT_PX = 32;

let last = { x: Number.NaN, y: Number.NaN };

if (typeof window !== "undefined") {
  window.addEventListener("pointerdown", (e) => (last = { x: e.clientX, y: e.clientY }), {
    capture: true,
    passive: true,
  });
}

/**
 * 방금 누른 자리를 적어 두고, 그 자리를 곧바로 다시 누른 것인지 알려 준다.
 * 다른 곳을 누른 것은 새로 나타난 것을 보고 누른 것이라 막지 않는다. 키보드로 누른 것도 그렇다.
 */
export function watchSecondTap(): (e: { clientX: number; clientY: number; detail: number }) => boolean {
  const { x, y } = last;
  const until = performance.now() + SETTLE_MS;
  return (e) =>
    e.detail > 0 && performance.now() < until && Math.hypot(e.clientX - x, e.clientY - y) < SAME_SPOT_PX;
}

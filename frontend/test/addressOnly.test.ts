import assert from "node:assert/strict";
import { test } from "node:test";
import { isPlainClick, pushAddress, replaceAddress } from "@/shared/lib/addressOnly";

function fakeWindow(start: string) {
  const entries = [new URL(start, "https://example.test").href];
  const at = (href: string) => new URL(href, entries[entries.length - 1]).href;
  const location = {
    get href() {
      return entries[entries.length - 1];
    },
  };
  const history = {
    pushState: (_data: unknown, _unused: string, href: string) => entries.push(at(href)),
    replaceState: (_data: unknown, _unused: string, href: string) => {
      entries[entries.length - 1] = at(href);
    },
  };
  Object.defineProperty(globalThis, "window", { value: { location, history }, configurable: true });
  return () => entries.map((href) => href.replace("https://example.test", ""));
}

test("같은 곳을 두 번 눌러도 기록에는 한 번만 쌓인다", () => {
  const entries = fakeWindow("/list/");
  pushAddress("/list/?page=2");
  pushAddress("/list/?page=2");
  assert.deepEqual(entries(), ["/list/", "/list/?page=2"]);
  pushAddress("/list/?page=3");
  replaceAddress("/list/?page=4");
  assert.deepEqual(entries(), ["/list/", "/list/?page=2", "/list/?page=4"]);
});

test("넘긴 표시를 베껴서 Next가 원래 것에 적지 못하게 한다", () => {
  const got: unknown[] = [];
  fakeWindow("/list/");
  window.history.pushState = (data: unknown) => void got.push(data);
  const mark = { here: true };
  pushAddress("/list/?open=1", mark);
  assert.deepEqual(got, [mark]);
  assert.notEqual(got[0], mark);
});

test("새 탭으로 여는 누름은 브라우저에 맡긴다", () => {
  const click = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
  type Click = Parameters<typeof isPlainClick>[0];
  assert.equal(isPlainClick(click as Click), true);
  for (const other of [{ button: 1 }, { metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }]) {
    assert.equal(isPlainClick({ ...click, ...other } as Click), false);
  }
});

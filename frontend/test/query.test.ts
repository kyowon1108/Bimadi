import assert from "node:assert/strict";
import { test } from "node:test";
import { withQuery } from "@/shared/lib/withQuery";

test("조건이 있을 때만 ?를 붙인다. URLSearchParams.size가 없는 옛 브라우저에서도 같다", () => {
  Object.defineProperty(URLSearchParams.prototype, "size", { value: undefined, configurable: true });
  assert.equal(withQuery("/list/", new URLSearchParams()), "/list/");
  assert.equal(withQuery("/list/", new URLSearchParams({ q: "국장", page: "2" })), "/list/?q=%EA%B5%AD%EC%9E%A5&page=2");
});

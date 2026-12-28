// 화면 코드가 오기 전에 미리 보내는 요청
import assert from "node:assert/strict";
import { test } from "node:test";
import { FIRST_REQUESTS_SCRIPT } from "@/shared/api/firstRequests";

test("asks for the to-dos before the screen code arrives", () => {
  assert.match(FIRST_REQUESTS_SCRIPT, /"\/":\["\/api\/v1\/me","\/api\/v1\/notices\?purpose=all&sort=deadline","\/api\/v1\/term"\]/);
});

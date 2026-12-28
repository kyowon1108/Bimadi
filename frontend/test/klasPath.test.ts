import assert from "node:assert/strict";
import { test } from "node:test";
import { formatKlasPath } from "@/features/guide/klasPath";

test("converts > separator to › cleanly", () => {
  assert.equal(
    formatKlasPath("대학생활 > 학적관리 > 휴복학 신청"),
    "대학생활 › 학적관리 › 휴복학 신청",
  );
  assert.equal(
    formatKlasPath("대학생활 > 학적관리 > 휴복학 신청", true),
    "KLAS › 대학생활 › 학적관리 › 휴복학 신청",
  );
});

test("does not duplicate KLAS root and handles empty input", () => {
  assert.equal(
    formatKlasPath("KLAS › 대학생활 › 수강관리", true),
    "KLAS › 대학생활 › 수강관리",
  );
  assert.equal(formatKlasPath(""), "");
  assert.equal(formatKlasPath(null, true), "");
});

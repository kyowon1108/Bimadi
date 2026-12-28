// 앱 안의 창을 알아보고 밖으로 여는 길
import assert from "node:assert/strict";
import { test } from "node:test";
import { isInApp, outsideUrl } from "@/features/reminders/inApp";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko)";
const ANDROID = "Mozilla/5.0 (Linux; Android 15; SM-S931N{wv}) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/140.0 Mobile Safari/537.36";
const PAGE = "https://bimadi.app/notice/?id=1";

test("tells a window inside an app from a browser", () => {
  assert.equal(isInApp(`${IPHONE} Version/18.0 Mobile/15E148 Safari/604.1`), false);
  assert.equal(isInApp(`${IPHONE} CriOS/140.0 Mobile/15E148 Safari/604.1`), false);
  assert.equal(isInApp(`${IPHONE} Mobile/15E148`), true);
  assert.equal(isInApp(ANDROID.replace("{wv}", "")), false);
  assert.equal(isInApp(ANDROID.replace("{wv}", "; wv")), true);
  assert.equal(isInApp(`${ANDROID.replace("{wv}", "")} KAKAOTALK 25.1`), true);
});

test("opens outside only where there is a way", () => {
  assert.equal(outsideUrl(PAGE, `${IPHONE} KAKAOTALK 25.1`), `kakaotalk://web/openExternal?url=${encodeURIComponent(PAGE)}`);
  assert.match(outsideUrl(PAGE, ANDROID), /^intent:\/\/bimadi\.app\/notice\/\?id=1#Intent;scheme=https;/);
  assert.equal(outsideUrl(PAGE, `${IPHONE} Mobile/15E148`), "");
});

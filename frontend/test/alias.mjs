// 화면 시험이 `@/`와 확장자 없는 import를 풀게 한다. 의존성 없이 Node의 타입 벗기기로 .ts를 바로 돌린다.
// Node 22.15부터 된다(`registerHooks`). 배포 검사 이미지는 22.24다.
import { existsSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const SRC = new URL("../src/", import.meta.url);

registerHooks({
  resolve(specifier, context, next) {
    let target = specifier;
    if (specifier.startsWith("@/")) target = new URL(specifier.slice(2), SRC).href;
    else if (specifier.startsWith(".") && context.parentURL) target = new URL(specifier, context.parentURL).href;
    if (target.startsWith("file:")) {
      const path = fileURLToPath(target);
      if (!existsSync(path) || !/\.[a-z]+$/.test(path)) {
        for (const tail of [".ts", "/index.ts"]) {
          if (existsSync(path + tail)) return next(pathToFileURL(path + tail).href, context);
        }
      }
    }
    return next(target, context);
  },
});

/** 다른 앱이 연 창. 아이폰의 앱 안 창에는 `Safari/`가 없고, 안드로이드의 것에는 `wv`가 있다. */
export function isInApp(ua = navigator.userAgent): boolean {
  if (/KAKAOTALK|everytime|Instagram|FBAN|FBAV|NAVER\(inapp/i.test(ua) || /; wv\)/.test(ua)) return true;
  return /iPhone|iPad|iPod/.test(ua) && !/Safari\//.test(ua);
}

/** 앱 안의 창에서 밖의 브라우저로 여는 주소. 길이 없으면(아이폰의 다른 앱) 빈 글자다. */
export function outsideUrl(url: string, ua = navigator.userAgent): string {
  if (/KAKAOTALK/i.test(ua)) return `kakaotalk://web/openExternal?url=${encodeURIComponent(url)}`;
  if (/Android/.test(ua)) return `intent://${url.replace(/^https?:\/\//, "")}#Intent;scheme=https;action=android.intent.action.VIEW;end`;
  return "";
}

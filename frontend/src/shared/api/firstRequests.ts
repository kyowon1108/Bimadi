/**
 * 화면 코드가 오기를 기다리지 않고 HTML을 읽자마자 보내는 요청.
 * 여기 주소는 `client.ts`가 만드는 주소와 글자까지 같아야 한다. 다르면 두 번 받는다.
 */
const HOME_FEED = "/api/v1/notices?purpose=all&sort=deadline";
const LIST_FEED = "/api/v1/notices?purpose=all&sort=deadline&include_closed=true";

/** 주소 조건(?...)이 없을 때만 미리 보내는 요청. */
const FIRST_CLEAN: Record<string, string[]> = {
  "/": ["/api/v1/me", HOME_FEED, "/api/v1/term"],
  "/list/": ["/api/v1/me", LIST_FEED],
  "/ask/": ["/api/v1/themes"],
  "/meals/": ["/api/v1/meals"],
};

/** 주소 조건이 붙어도 화면이 똑같이 묻는 요청. */
const FIRST_ALWAYS: Record<string, string[]> = {
  "/saved/": ["/api/v1/bookmarks"],
  "/schedule/": ["/api/v1/bookmarks", "/api/v1/calendar", "/api/v1/term"],
  "/me/": ["/api/v1/me", "/api/v1/meta"],
};
const KEEP_MS = 8000;

type Waiting = { at: number; reply: Promise<Response> };
type WithFirst = Window & { __first?: Record<string, Waiting | undefined> };

/** `<head>`에 넣는 코드. 홈·목록·학식은 조건이 붙으면 화면이 직접 묻는다. */
export const FIRST_REQUESTS_SCRIPT = `try{var f=window.__first={},l=location,p=l.pathname,u=${JSON.stringify(FIRST_ALWAYS)}[p]||(l.search?[]:(${JSON.stringify(FIRST_CLEAN)}[p]||[]));if(p==="/notice/"||p.indexOf("/notices/")===0||p.indexOf("/n/")===0){var i=new URLSearchParams(l.search).get("id")||(p==="/notice/"?"":decodeURIComponent(p.split("/")[2]||""));if(i){var e=encodeURIComponent(i);u=["/api/v1/notices/"+e,"/api/v1/notices/"+e+"/related","/api/v1/me"]}}else if(p==="/ask/view/"){var q=(new URLSearchParams(l.search).get("id")||"").trim();if(q)u=["/api/v1/questions/"+encodeURIComponent(q)]}u.forEach(function(a){var r=fetch(a,{credentials:"include"});r.catch(function(){});f[a]={at:Date.now(),reply:r}})}catch(e){}`;

/** 먼저 보내 둔 요청이 있으면 한 번만 꺼내 쓴다. */
export function takeFirstRequest(url: string): Promise<Response> | null {
  if (typeof window === "undefined") return null;
  const first = (window as WithFirst).__first;
  const waiting = first?.[url];
  if (!first || !waiting) return null;
  delete first[url];
  return Date.now() - waiting.at < KEEP_MS ? waiting.reply : null;
}

/** 찜이나 내 정보를 바꾸면 그 전에 물어 둔 답은 옛것이다. */
export function dropFirstRequests(): void {
  if (typeof window !== "undefined") delete (window as WithFirst).__first;
}

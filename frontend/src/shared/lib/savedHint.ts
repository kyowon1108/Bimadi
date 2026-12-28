/** 이 기기에서 마지막으로 본 찜의 수. 개인정보 처리방침의 `기기에 두는 설정`에 적혀 있다. */
export const SAVED_COUNT_KEY = "bimadi-saved-count";

/**
 * `<head>`에서 그리기 전에 돈다. 찜이 있던 기기면 홈의 뼈대에 할 일 자리가 처음부터 있다(home.css).
 * 화면 코드가 온 뒤에 끼워 넣으면 아래가 한 번 밀린다.
 */
export const SAVED_HINT_SCRIPT = `try{if(Number(localStorage.getItem("${SAVED_COUNT_KEY}"))>0)document.documentElement.setAttribute("data-saved","")}catch(e){}`;

import { createContext, type ReactNode } from "react";

/** 데스크톱 왼쪽 메뉴 맨 아래에 놓을 것. 공용 부품이 기능을 거꾸로 가져다 쓰지 않게 providers.tsx가 넣어 준다. */
export const RailFoot = createContext<ReactNode>(null);

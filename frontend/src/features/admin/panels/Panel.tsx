import type { ReactNode } from "react";
import styles from "../admin.module.css";

/** 1200px부터 열두 칸 가운데 4, 6, 8, 12칸. tall은 4칸이고 두 줄 높이다. 이름은 admin.module.css에 있다 */
export type PanelSize = "third" | "half" | "wide" | "tall" | "full";

/** 칸 하나. 상자 없이 제목과 여백으로 나눈다. 제목 줄 오른쪽에는 한도나 합계를 짧게 둔다. */
export function Panel({
  title,
  count,
  aside,
  size = "third",
  children,
}: {
  title: string;
  /** 제목 옆에 옅게 붙는 수 */
  count?: number;
  aside?: ReactNode;
  size?: PanelSize;
  children: ReactNode;
}) {
  return (
    <section aria-label={title} className={`${styles.panel} ${styles[size] ?? ""}`}>
      <header className={styles.panelHead}>
        <h2>
          {title}
          {count !== undefined && <span>{count}</span>}
        </h2>
        {aside !== undefined && <p>{aside}</p>}
      </header>
      {children}
    </section>
  );
}

/** 넓은 화면에서 본문과 곁들이는 칸. 폰에서는 차례로 쌓인다. */
export function Split({ main, side }: { main: ReactNode; side: ReactNode }) {
  return (
    <div className={styles.split}>
      <div>{main}</div>
      <div>{side}</div>
    </div>
  );
}

export function Empty({ children = "자료 없음" }: { children?: ReactNode }) {
  return <p className={styles.empty}>{children}</p>;
}

/** 이 칸만 읽지 못했다. 다른 칸은 그대로 쓸 수 있다 */
export function LoadFailed() {
  return (
    <p role="alert" className={`${styles.empty} ${styles.critical}`}>
      불러오지 못했어요
    </p>
  );
}

import { CaretDown } from "@phosphor-icons/react";
import styles from "../admin.module.css";

/** 긴 목록의 끝. 편 뒤에도 남아 있어 다시 접을 수 있다. */
export function ShowAll({ total, most, open, onToggle }: { total: number; most: number; open: boolean; onToggle: (open: boolean) => void }) {
  if (total <= most) return null;
  return (
    <button type="button" aria-expanded={open} onClick={() => onToggle(!open)} className={styles.showAll}>
      모두 {total}
      <CaretDown size={14} weight="bold" aria-hidden />
    </button>
  );
}

import { CaretDown, CaretLeft, CaretRight, MagnifyingGlassMinus, X } from "@phosphor-icons/react";
import { useState } from "react";
import { Sheet } from "@/shared/ui/Sheet";
import { RANGE_NAMES, type RangeName, type TimeRange } from "./adminApi";
import styles from "./admin.module.css";
import { formatBetween } from "./units";

const LABELS: Record<RangeName, string> = { "15m": "15분", "1h": "1시간", "6h": "6시간", "24h": "24시간", "7d": "7일", "14d": "14일" };
const MOVES = [
  { by: "back", name: "이전 기간", icon: CaretLeft },
  { by: "out", name: "넓혀 보기", icon: MagnifyingGlassMinus },
  { by: "forward", name: "다음 기간", icon: CaretRight },
] as const;

export interface RangePickerProps {
  range: TimeRange;
  onRange: (range: TimeRange) => void;
  onMove: (by: "back" | "forward" | "out") => void;
  /** 새 기간을 받는 중. 보이는 것은 앞의 기간이라 옮기면 그것을 기준으로 셈한다 */
  isChanging: boolean;
}

/** 보는 동안. 1200px부터 줄로 펼치고, 그보다 좁으면 단추 하나가 창을 연다. */
export function RangePicker(props: RangePickerProps) {
  return (
    <>
      <RangeLine {...props} />
      <RangeButton {...props} />
    </>
  );
}

function Ranges({ range, onRange }: Pick<RangePickerProps, "range" | "onRange">) {
  return (
    <div role="group" aria-label="기간" className={styles.ranges}>
      {RANGE_NAMES.map((name) => (
        <button key={name} type="button" aria-pressed={"last" in range && range.last === name} onClick={() => onRange({ last: name })}>
          {LABELS[name]}
        </button>
      ))}
    </div>
  );
}

function RangeLine({ range, onRange, onMove, isChanging }: RangePickerProps) {
  return (
    <div className={styles.rangeLine}>
      {"from" in range && (
        <button type="button" aria-label="확대 풀기" title="확대 풀기" onClick={() => onRange({ last: "1h" })} className={styles.zoomed}>
          {formatBetween(range.from, range.to)}
          <X size={14} weight="bold" aria-hidden />
        </button>
      )}
      <Ranges range={range} onRange={onRange} />
      <div role="group" aria-label="기간 옮기기" className={styles.moves}>
        {MOVES.map(({ by, name, icon: Icon }) => (
          <button key={by} type="button" aria-label={name} title={name} disabled={isChanging} onClick={() => onMove(by)} className={styles.iconButton}>
            <Icon size={18} aria-hidden />
          </button>
        ))}
      </div>
    </div>
  );
}

function RangeButton({ range, onRange, onMove, isChanging }: RangePickerProps) {
  const [open, setOpen] = useState(false);
  const shown = "from" in range ? formatBetween(range.from, range.to) : LABELS[range.last];
  const choose = (next: TimeRange) => {
    onRange(next);
    setOpen(false);
  };
  return (
    <div className={styles.rangeButton}>
      <button type="button" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <span className="sr-only">기간 </span>
        <span>{shown}</span>
        <CaretDown size={14} weight="bold" aria-hidden />
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title="기간">
        <div className={styles.rangeSheet}>
          {"from" in range && <p>{shown}</p>}
          <Ranges range={range} onRange={choose} />
          <div role="group" aria-label="기간 옮기기" className={styles.moves}>
            {MOVES.map(({ by, name, icon: Icon }) => (
              <button key={by} type="button" disabled={isChanging} onClick={() => onMove(by)}>
                <Icon size={18} aria-hidden />
                {name}
              </button>
            ))}
          </div>
        </div>
      </Sheet>
    </div>
  );
}

"use client";

import { type ReactNode, useId } from "react";
import styles from "../admin.module.css";
import { formatValue, type Unit } from "../units";
import { useCursor } from "./cursor";
import { useDashboard } from "./DashboardContext";
import { type Drawn, Overlay } from "./Overlay";
import { slotLabel } from "./timeAxis";
import { usePlotEvents } from "./usePlotEvents";

/** 그림을 그리는 자리. 마우스, 손가락, 화살표를 받고 화면 낭독기에 고른 값을 말한다. */
export function PlotFrame({
  title,
  drawn,
  unit,
  children,
}: {
  title: string;
  drawn: readonly Drawn[];
  unit: Unit;
  /** 마우스가 움직여도 다시 그리지 않는다 */
  children: ReactNode;
}) {
  const id = useId();
  const { data } = useDashboard();
  const { at, panel } = useCursor();
  const events = usePlotEvents(id);
  const last = data.window.points - 1;
  const shown = panel === id && at !== null ? at : last;
  const text = drawn.map((s) => `${s.label} ${formatValue(s.values[shown], unit)}`).join(", ");
  return (
    <div
      {...events}
      role="slider"
      tabIndex={0}
      aria-label={title}
      aria-valuemin={0}
      aria-valuemax={last}
      aria-valuenow={shown}
      aria-valuetext={`${slotLabel(data.window, shown)} ${text}`}
      className={styles.plot}
    >
      {children}
      <Overlay panel={id} series={drawn} unit={unit} />
    </div>
  );
}

"use client";

import { createContext, useContext } from "react";
import type { Dashboard } from "../adminApi";

export interface Shown {
  data: Dashboard;
  /** 그래프에서 끌어 고른 동안을 크게 본다 */
  zoom: (from: number, to: number) => void;
}

export const DashboardContext = createContext<Shown | null>(null);

export function useDashboard(): Shown {
  const shown = useContext(DashboardContext);
  if (!shown) throw new Error("DashboardContext가 없다");
  return shown;
}

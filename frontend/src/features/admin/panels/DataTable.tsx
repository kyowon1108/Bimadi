"use client";

import { type ReactNode, useState } from "react";
import { Fold } from "@/features/term/Fold";
import styles from "../admin.module.css";
import { Empty } from "./Panel";
import { ShowAll } from "./ShowAll";

export interface Column<T> {
  id: string;
  title: string;
  cell: (row: T) => ReactNode;
  /** 있으면 제목을 눌러 차례를 바꾼다. 값이 없으면 맨 아래로 간다 */
  sort?: (row: T) => number | string | null;
  left?: boolean;
  /** 폰에서 이름과 같은 줄 오른쪽에 선다. 상태처럼 먼저 볼 값 하나 */
  lead?: boolean;
}

interface Order {
  id: string;
  down: boolean;
}

export interface DataTableProps<T> {
  label: string;
  columns: readonly Column<T>[];
  rows: readonly T[];
  rowKey: (row: T) => string;
  empty?: string;
  /** 정상이라 옅게 보일 줄 */
  quiet?: (row: T) => boolean;
  /** 이보다 길면 앞의 것만 보이고 나머지는 눌러서 편다 */
  most?: number;
}

/** 차례를 바꿀 수 있는 표. 처음 차례는 받은 그대로다. 폰에서는 한 줄이 한 묶음이 된다. */
export function DataTable<T>({ label, columns, rows, rowKey, empty, quiet, most = Number.POSITIVE_INFINITY }: DataTableProps<T>) {
  const [order, setOrder] = useState<Order | null>(null);
  const [all, setAll] = useState(false);
  const by = columns.find((c) => c.id === order?.id)?.sort;
  const sorted = by && order ? [...rows].sort((a, b) => compare(by(a), by(b), order.down)) : rows;
  const press = (id: string) => setOrder((prev) => (prev?.id === id ? { id, down: !prev.down } : { id, down: true }));

  if (rows.length === 0) return <Empty>{empty}</Empty>;
  return (
    <>
      <div className={styles.scroll}>
        {/* 폰에서는 display가 바뀌어 표로 읽히지 않는다. 역할을 적어 둔다 */}
        <table role="table" className={styles.table} aria-label={label} data-short={rows.length < 6 ? "" : undefined}>
          <thead role="rowgroup">
            <tr role="row">
              {columns.map((c) => {
                const on = order?.id === c.id;
                return (
                  <th
                    key={c.id}
                    role="columnheader"
                    scope="col"
                    className={c.left ? styles.left : undefined}
                    data-plain={c.sort ? undefined : ""}
                    aria-sort={on ? (order.down ? "descending" : "ascending") : c.sort ? "none" : undefined}
                  >
                    {c.sort ? (
                      <button type="button" onClick={() => press(c.id)}>
                        {c.title}
                        {on && <span aria-hidden> {order.down ? "↓" : "↑"}</span>}
                      </button>
                    ) : (
                      c.title
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody role="rowgroup">
            {(all ? sorted : sorted.slice(0, most)).map((row) => (
              <tr key={rowKey(row)} role="row" className={quiet?.(row) ? styles.quiet : undefined}>
                {columns.map((c, i) => (
                  <td key={c.id} role="cell" data-title={i === 0 || c.lead ? undefined : c.title} className={`${c.left ? styles.left : ""} ${c.lead ? styles.lead : ""}`}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ShowAll total={rows.length} most={most} open={all} onToggle={setAll} />
    </>
  );
}

/** 문제 있는 줄만 펼치고 정상인 줄은 수만 보이게 접어 둔다. */
export function TroubleTable<T>({ isFine, fine, ...table }: Omit<DataTableProps<T>, "quiet" | "most" | "columns"> & {
  isFine: (row: T) => boolean;
  /** 정상인 줄에서 볼 칸 */
  fine: readonly Column<T>[];
  columns: readonly Column<T>[];
}) {
  const { rows, label, empty } = table;
  const bad = rows.filter((row) => !isFine(row));
  const good = rows.filter(isFine);
  if (rows.length === 0) return <Empty>{empty}</Empty>;
  return (
    <>
      {bad.length > 0 && <DataTable {...table} rows={bad} />}
      <Fold title="정상" count={good.length}>
        <DataTable {...table} label={`${label} 정상`} columns={fine} rows={good} quiet={isFine} />
      </Fold>
    </>
  );
}

function compare(a: number | string | null, b: number | string | null, down: boolean): number {
  if (a === null || b === null) return Number(a === null) - Number(b === null);
  const way = a < b ? -1 : a > b ? 1 : 0;
  return down ? -way : way;
}

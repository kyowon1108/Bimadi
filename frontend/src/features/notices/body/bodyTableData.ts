import { cleanInvisible } from "./bodyTextUtils";
import {
  type AnalyzedTable,
  DIVIDER_LINE_RE,
  type KvGroup,
  type KvRow,
  type ResolvedCell,
  type StackedField,
  type StackedRow,
} from "./bodyTypes";

const LONG_CELL_CHARS = 35;

interface GridSlot {
  resolved: ResolvedCell;
  originRow: number;
}

interface ResolvedRow {
  cells: ResolvedCell[];
  headCells: ResolvedCell[];
  valueCells: ResolvedCell[];
  allHead: boolean;
}

function visibleCellLines(rawText: string): string[] {
  return cleanInvisible(rawText)
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !DIVIDER_LINE_RE.test(line) && !/^[□▫]$/.test(line));
}

function hasCellText(cell: ResolvedCell): boolean {
  return visibleCellLines(cell.text).length > 0;
}

function isLongBodyCell(cell: ResolvedCell): boolean {
  const lines = visibleCellLines(cell.text);
  if (lines.length === 0) return false;
  const joined = lines.join("\n");
  return joined.length >= LONG_CELL_CHARS || (lines.length >= 3 && joined.length >= 20);
}

interface ColumnSpanGroup {
  startCol: number;
  endCol: number;
  cells: ResolvedCell[];
}

function rowToSpanGroups(
  slots: (GridSlot | undefined)[],
  totalCols: number,
): ColumnSpanGroup[] {
  const groups: ColumnSpanGroup[] = [];
  let c = 0;
  while (c < totalCols) {
    const slot = slots[c];
    if (!slot) {
      c += 1;
      continue;
    }
    let endCol = c;
    while (endCol + 1 < totalCols && slots[endCol + 1]?.resolved === slot.resolved) {
      endCol += 1;
    }
    groups.push({ startCol: c, endCol, cells: [slot.resolved] });
    c = endCol + 1;
  }
  return groups;
}

function canMergeRowspanSubrow(
  prevGroups: ColumnSpanGroup[],
  nextGroups: ColumnSpanGroup[],
): number {
  if (prevGroups.length !== nextGroups.length || prevGroups.length < 2) return -1;
  // 첫 칸(주제·구분)이 다른 줄은 저마다 다른 항목이므로 합치지 않는다
  if (prevGroups[0].cells[0] !== nextGroups[0].cells[0]) return -1;

  let diffIdx = -1;
  for (let i = 0; i < prevGroups.length; i += 1) {
    const a = prevGroups[i];
    const b = nextGroups[i];
    if (a.startCol !== b.startCol || a.endCol !== b.endCol) return -1;
    const sameCell = a.cells.length === 1 && b.cells.length === 1 && a.cells[0] === b.cells[0];
    if (!sameCell) {
      if (diffIdx !== -1) return -1;
      diffIdx = i;
    }
  }
  return diffIdx > 0 ? diffIdx : -1;
}

function buildStackedRows(
  rows: ResolvedCell[][],
  grid: (GridSlot | undefined)[][],
  totalCols: number,
  headRowCount: number,
): StackedRow[] {
  if (totalCols < 3 || rows.length < 2) return [];

  // 머리글이라고 적힌 줄이 있을 때만 묶는다. 첫 줄을 머리글로 짐작하면 값이 엉뚱한 이름에 붙는다
  if (headRowCount === 0 || headRowCount >= rows.length) return [];

  let hasLong = false;
  for (let r = headRowCount; r < rows.length && !hasLong; r += 1) {
    for (const cell of rows[r]) {
      if (isLongBodyCell(cell)) {
        hasLong = true;
        break;
      }
    }
  }
  if (!hasLong) return [];

  const colHeaders: string[] = [];
  for (let c = 0; c < totalCols; c += 1) {
    const parts: string[] = [];
    let lastCell: ResolvedCell | null = null;
    for (let r = 0; r < headRowCount; r += 1) {
      const slot = grid[r]?.[c];
      if (!slot || slot.resolved === lastCell) continue;
      lastCell = slot.resolved;
      const text = visibleCellLines(slot.resolved.text).join(" ").replace(/\s+/g, " ").trim();
      if (text && parts[parts.length - 1] !== text) parts.push(text);
    }
    colHeaders.push(parts.join(" "));
  }

  const mergedGroups: ColumnSpanGroup[][] = [];
  for (let r = headRowCount; r < rows.length; r += 1) {
    const current = rowToSpanGroups(grid[r] ?? [], totalCols);
    if (current.length === 0) continue;
    const prev = mergedGroups[mergedGroups.length - 1];
    const diffIdx = prev ? canMergeRowspanSubrow(prev, current) : -1;
    if (prev && diffIdx > 0) {
      for (const nextCell of current[diffIdx].cells) {
        if (!prev[diffIdx].cells.includes(nextCell)) {
          prev[diffIdx].cells.push(nextCell);
        }
      }
    } else {
      mergedGroups.push(current);
    }
  }

  const stacked: StackedRow[] = [];
  for (const rowGroups of mergedGroups) {
    const fields: StackedField[] = [];
    for (const group of rowGroups) {
      const nonEmpty = group.cells.filter(hasCellText);
      if (nonEmpty.length === 0) continue;
      if (group.startCol === 0 && group.endCol === totalCols - 1 && rowGroups.length === 1) {
        fields.push({ header: "", cells: nonEmpty, fullRow: true });
        continue;
      }
      const labels: string[] = [];
      for (let c = group.startCol; c <= group.endCol; c += 1) {
        const h = colHeaders[c];
        if (h && !labels.includes(h)) labels.push(h);
      }
      fields.push({ header: labels.join(", "), cells: nonEmpty });
    }
    if (fields.length > 0) stacked.push({ fields });
  }
  return stacked;
}

/** 표의 rowspan·colspan을 펼쳐 키-값 표인지, 넓은 줄 묶음 표인지, 일반 격자 표인지 분석한다. */
export function analyzeTable(rows: ResolvedCell[][]): AnalyzedTable {
  if (rows.length === 0) {
    return {
      totalCols: 0,
      kind: "grid",
      bannerRow: null,
      kvRows: [],
      headRowCount: 0,
      stackedRows: [],
    };
  }

  const grid: (GridSlot | undefined)[][] = [];
  let totalCols = 0;

  for (let r = 0; r < rows.length; r += 1) {
    if (!grid[r]) grid[r] = [];
    let c = 0;
    for (const resolved of rows[r]) {
      while (grid[r][c]) c += 1;
      const colSpan = Math.max(1, resolved.cell.cols ?? 1);
      const rowSpan = Math.max(1, resolved.cell.rows ?? 1);
      for (let dr = 0; dr < rowSpan; dr += 1) {
        if (!grid[r + dr]) grid[r + dr] = [];
        for (let dc = 0; dc < colSpan; dc += 1) {
          grid[r + dr][c + dc] = { resolved, originRow: r };
        }
      }
      c += colSpan;
      if (c > totalCols) totalCols = c;
    }
  }

  let headRowCount = 0;
  for (let r = 0; r < rows.length; r += 1) {
    const row = rows[r];
    if (row.length > 0 && row.every((item) => item.cell.head === true)) {
      headRowCount += 1;
    } else {
      break;
    }
  }
  if (headRowCount === rows.length) headRowCount = rows.length > 1 ? 1 : 0;

  if (totalCols === 2) {
    const hasBanner = headRowCount === 1 && rows.length > 1;
    const bodyRows = hasBanner ? rows.slice(1) : rows;
    const isSimpleKv = bodyRows.every((row) => row.length === 2 && (row[0].cell.rows ?? 1) === 1);
    if (isSimpleKv && bodyRows.length > 0) {
      return {
        totalCols,
        kind: "kv",
        bannerRow: hasBanner ? rows[0] : null,
        kvRows: bodyRows.map((row) => ({
          parentCell: null,
          parentKey: null,
          labelCells: [row[0]],
          valueCell: row[1],
        })),
        headRowCount: hasBanner ? 1 : 0,
        stackedRows: [],
      };
    }
  }

  const resolvedRows: ResolvedRow[] = rows.map((row, r) => {
    const slots = grid[r] ?? [];
    const seen = new Set<ResolvedCell>();
    const ordered: { resolved: ResolvedCell; isHead: boolean }[] = [];
    for (let c = 0; c < totalCols; c += 1) {
      const slot = slots[c];
      if (!slot || seen.has(slot.resolved)) continue;
      seen.add(slot.resolved);
      ordered.push({ resolved: slot.resolved, isHead: slot.resolved.cell.head === true });
    }
    const headCells = ordered.filter((x) => x.isHead).map((x) => x.resolved);
    const valueCells = ordered.filter((x) => !x.isHead).map((x) => x.resolved);
    return {
      cells: row,
      headCells,
      valueCells,
      allHead: ordered.length > 0 && valueCells.length === 0,
    };
  });

  const nonBannerRows = headRowCount === 1 ? resolvedRows.slice(1) : resolvedRows;
  const isHierarchicalKv =
    totalCols >= 2 &&
    nonBannerRows.length > 0 &&
    nonBannerRows.every((r) => r.valueCells.length === 1 && r.headCells.length >= 1);

  if (isHierarchicalKv) {
    const kvRows: KvRow[] = nonBannerRows.map((r) => {
      if (r.headCells.length >= 2) {
        return {
          parentCell: r.headCells[0],
          parentKey: r.headCells[0].text.trim(),
          labelCells: r.headCells.slice(1),
          valueCell: r.valueCells[0],
        };
      }
      return {
        parentCell: null,
        parentKey: null,
        labelCells: [r.headCells[0]],
        valueCell: r.valueCells[0],
      };
    });
    return {
      totalCols,
      kind: "kv",
      bannerRow: headRowCount === 1 ? rows[0] : null,
      kvRows,
      headRowCount,
      stackedRows: [],
    };
  }

  return {
    totalCols,
    kind: "grid",
    bannerRow: null,
    kvRows: [],
    headRowCount,
    stackedRows: buildStackedRows(rows, grid, totalCols, headRowCount),
  };
}

export function groupKvRows(kvRows: KvRow[]): KvGroup[] {
  const groups: KvGroup[] = [];
  for (const row of kvRows) {
    const prev = groups[groups.length - 1];
    const sameParent =
      row.parentCell !== null &&
      prev &&
      prev.parentCell !== null &&
      (row.parentCell === prev.parentCell ||
        (Boolean(row.parentKey) &&
          row.parentKey === prev.parentKey &&
          row.parentCell.spans.length === 0 &&
          prev.parentCell.spans.length === 0));
    if (sameParent) {
      prev.entries.push({ labelCells: row.labelCells, valueCell: row.valueCell });
    } else {
      groups.push({
        parentCell: row.parentCell,
        parentKey: row.parentKey,
        entries: [{ labelCells: row.labelCells, valueCell: row.valueCell }],
      });
    }
  }
  return groups;
}

import type { ColumnComponent } from "tabulator-tables";

/** The one arrow of a sortable column head (Anton, 2026-12-25: "why do you give both up and down arrows? I thought the
 * arrow in which way it is sorted is shown"): strong and pointing the way the list is sorted by this column; pale,
 * pointing the way a first click would sort, while it is not. Tabulator calls it again at each change. */
export const headerSortElement = (column: ColumnComponent, dir: "asc" | "desc" | "none"): string => {
  const way = dir === "none" ? (column.getDefinition().headerSortStartingDir ?? "asc") : dir;
  return `<i class="arrow ${way === "asc" ? "up" : "down"} icon grid-sort${dir === "none" ? "" : " active"}" aria-hidden="true"></i>`;
};

/** The arrow every sortable column head shows (Anton, 2026-12-25: "I do not see an icon with up/down arrow for sorting"):
 * both arrows while the list is not sorted by it, one once it is. Tabulator calls it again at each change. */
export const headerSortElement = (_column: unknown, dir: "asc" | "desc" | "none"): string =>
  `<i class="${dir === "asc" ? "sort up" : dir === "desc" ? "sort down" : "sort"} icon grid-sort${dir === "none" ? "" : " active"}" aria-hidden="true"></i>`;

import { createEffect, createSignal, on, onCleanup, onMount } from "solid-js";
import { TabulatorFull as Tabulator, type ColumnDefinition, type RowComponent } from "tabulator-tables";
import "tabulator-tables/dist/css/tabulator_simple.min.css";
import { searchPrsScores, type ListSort, type PrsScoreRow } from "../api/client";
import { FilterBar, GridFilters, type FilterKind } from "./gridFilter";
import { headerSortElement } from "./gridSort";

const escape = (text: string): string =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);

const PAGE = 200;

/** The score picker's catalog in Tabulator (the lead's scope 654797111, item 3): the catalog's own search order (names
 * first, then curated scores), 50 rows at a time loaded as the list scrolls, a tick per row (a click anywhere on the row
 * ticks it, the id's link excepted), the trait frozen at the left. The search box is the picker's; `query` is what it
 * settled on. */
export function ScorePickerGrid(props: {
  query: string;
  scored: Set<string>;
  chosen: Map<string, string>;
  onToggle: (row: PrsScoreRow) => void;
  onTotal: (total: number | null) => void;
  onFilters?: (filters: string[]) => void;
  onError: (message: string | null) => void;
}) {
  let holder!: HTMLDivElement;
  let grid: Tabulator | undefined;
  let built = false;
  const [total, setTotal] = createSignal<number | null>(null);
  const filters = new GridFilters(() => {
    props.onFilters?.(filters.query());
    if (grid && built) { props.onTotal(null); setTotal(null); void grid.setData(); }
  });

  onMount(() => {
    const columns: ColumnDefinition[] = [
      {
        title: "", field: "tick", width: 44, hozAlign: "center", headerSort: false, frozen: true, resizable: false,
        formatter: (cell) => {
          const id = String(cell.getRow().getData().pgs_id);
          return `<input type="checkbox" aria-label="Choose ${escape(id)}" ${props.chosen.has(id) ? "checked" : ""} tabindex="-1">`;
        },
      },
      {
        title: "Trait", field: "concept", frozen: true, minWidth: 220, widthGrow: 2,
        formatter: (cell) => {
          const row = cell.getRow().getData() as PrsScoreRow;
          const head = row.concept || row.trait || row.name;
          const sub = row.concept && row.trait && row.trait !== row.concept ? `<small class="muted">${escape(row.trait)}</small>` : "";
          const scored = props.scored.has(row.pgs_id) ? ` <span class="ui mini basic teal label">scored</span>` : "";
          return `<div><b>${escape(head)}</b>${scored}</div>${sub}`;
        },
      },
      {
        title: "Score", field: "pgs_id", minWidth: 130,
        formatter: (cell) => {
          const row = cell.getRow().getData() as PrsScoreRow;
          const link = `<a href="https://www.pgscatalog.org/score/${escape(row.pgs_id)}/" target="_blank" rel="noopener" class="picker-link">${escape(row.pgs_id)}</a>`;
          const caveat = row.percentile_available ? ""
            : `<small class="prs-caveat" title="Scoring gives a match rate only: no reference distribution to place a person in"><i class="info circle icon" aria-hidden="true"></i>no percentile yet</small>`;
          return `<div>${link}</div>${caveat}`;
        },
      },
      {
        title: "Variants", field: "n_variants", headerSortStartingDir: "desc", hozAlign: "right", minWidth: 120,
        formatter: (cell) => { const n = cell.getValue() as number | null; return n === null || n === undefined ? "" : n.toLocaleString(); },
      },
      { title: "Quality", field: "quality_label", headerSortStartingDir: "desc", minWidth: 120, formatter: (cell) => `<small>${escape(String(cell.getValue() ?? ""))}</small>` },
      {
        title: "Higher score means", field: "higher_percentile_means", minWidth: 200, widthGrow: 3,
        formatter: (cell) => cell.getValue() ? `<small>${escape(String(cell.getValue()))}</small>` : `<small class="muted">Not reviewed yet</small>`,
      },
    ];
    const KINDS: Record<string, FilterKind> = { concept: "text", pgs_id: "text", n_variants: "integer", quality_label: { choices: ["High", "Moderate", "Low"] }, higher_percentile_means: "text" };
    grid = new Tabulator(holder, {
      columns: columns.map((c) => { const kind = KINDS[String(c.field)]; return kind ? filters.column(c, kind) : c; }),
      index: "pgs_id",
      layout: "fitColumns",
      height: "480px",
      placeholder: "No score matches the search",
      rowFormatter: (row) => { row.getElement().classList.toggle("ticked", props.chosen.has(String(row.getData().pgs_id))); },
      columnDefaults: { resizable: true, vertAlign: "middle", headerSortTristate: true },
      sortMode: "remote",
      headerSortElement,
      ajaxURL: "catalog",
      progressiveLoad: "scroll",
      paginationSize: PAGE,
      progressiveLoadScrollMargin: 300,
      ajaxRequestFunc: async (_url: string, _config: unknown, params: { page: number; size: number; sort?: ListSort[] }) => {
        try {
          const page = await searchPrsScores(props.query, params.size, (params.page - 1) * params.size, params.sort?.[0], filters.query());
          props.onTotal(page.total);
          setTotal(page.total);
          props.onError(null);
          return { data: page.scores, last_page: Math.max(1, Math.ceil(page.total / params.size)) };
        } catch (e) {
          props.onError(String((e as Error).message));
          throw e;
        }
      },
    });
    filters.attach(grid);
    grid.on("tableBuilt", () => { built = true; });
    grid.on("rowClick", (event: UIEvent, row: RowComponent) => {
      if ((event.target as HTMLElement).closest("a")) return;
      props.onToggle(row.getData() as PrsScoreRow);
      row.reformat();
    });
  });

  // A settled search reads the catalog again from its first page.
  createEffect(on(() => props.query, () => {
    if (grid && built) { props.onTotal(null); void grid.setData(); }
  }, { defer: true }));
  // A chip removed above unticks its row.
  createEffect(on(() => props.chosen, () => {
    if (grid && built) for (const row of grid.getRows()) row.reformat();
  }, { defer: true }));
  onCleanup(() => grid?.destroy());

  return <div class="data-grid"><FilterBar filters={filters} total={total()} /><div class="score-picker-grid" ref={holder} /></div>;
}

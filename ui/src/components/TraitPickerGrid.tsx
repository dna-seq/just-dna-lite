import { createEffect, createSignal, on, onCleanup, onMount } from "solid-js";
import { TabulatorFull as Tabulator, type ColumnDefinition, type RowComponent } from "tabulator-tables";
import "tabulator-tables/dist/css/tabulator_simple.min.css";
import { searchPrsTraits, type ListSort, type PrsTrait, type TraitGrouping } from "../api/client";
import { FilterBar, GridFilters, type FilterKind } from "./gridFilter";
import { headerSortElement } from "./gridSort";

const escape = (text: string): string =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);

const PAGE = 200;

/** A trait as a reader sees it: the catalog joins the names of a score of several traits with a bare "|". */
export const traitName = (trait: string): string => trait.split("|").join(" + ");

/** The trait picker's list in Tabulator, as the score picker's (Anton, 2026-12-24: "let's rebuild large tables to
 * tabulator"): the API's order (largest first), 50 traits at a time loaded as the list scrolls, a click on a row ticks
 * it, the trait frozen at the left. The search and the grouping are the picker's. */
export function TraitPickerGrid(props: {
  query: string;
  groupBy: TraitGrouping;
  chosen: ReadonlyMap<string, PrsTrait>;
  onToggle: (trait: PrsTrait) => void;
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
          const trait = String(cell.getRow().getData().trait);
          return `<input type="checkbox" aria-label="Choose ${escape(trait)}" ${props.chosen.has(trait) ? "checked" : ""} tabindex="-1">`;
        },
      },
      { title: "Trait", field: "trait", frozen: true, minWidth: 240, widthGrow: 2,
        formatter: (cell) => `<b title="${escape(traitName(String(cell.getValue() ?? "")))}">${escape(traitName(String(cell.getValue() ?? "")))}</b>` },
      { title: "Also known as", field: "also_known_as", minWidth: 220, widthGrow: 3,
        formatter: (cell) => { const v = String(cell.getValue() ?? ""); return `<small class="muted" title="${escape(v)}">${escape(v)}</small>`; } },
      { title: "Scores", field: "n_scores", headerSortStartingDir: "desc", hozAlign: "right", minWidth: 110 },
      { title: "With a percentile", field: "n_with_percentile", headerSortStartingDir: "desc", hozAlign: "right", minWidth: 175,
        headerTooltip: "Scores with a reference distribution, so a person can be placed among others" },
    ];
    const KINDS: Record<string, FilterKind> = { trait: "text", also_known_as: "text", n_scores: "integer", n_with_percentile: "integer" };
    grid = new Tabulator(holder, {
      columns: columns.map((c) => { const kind = KINDS[String(c.field)]; return kind ? filters.column(c, kind) : c; }),
      index: "trait",
      layout: "fitColumns",
      // As tall as its rows up to 440 px: a fixed height left one match above an empty box.
      maxHeight: "440px",
      placeholder: "No trait matches the search",
      rowFormatter: (row) => { row.getElement().classList.toggle("ticked", props.chosen.has(String(row.getData().trait))); },
      columnDefaults: { resizable: true, vertAlign: "middle", headerSortTristate: true },
      sortMode: "remote",
      // The list opens largest first, and the arrow says so.
      initialSort: [{ column: "n_scores", dir: "desc" }],
      headerSortElement,
      ajaxURL: "traits",
      progressiveLoad: "scroll",
      paginationSize: PAGE,
      progressiveLoadScrollMargin: 300,
      ajaxRequestFunc: async (_url: string, _config: unknown, params: { page: number; size: number; sort?: ListSort[] }) => {
        try {
          const page = await searchPrsTraits(props.query, props.groupBy, params.size, (params.page - 1) * params.size, params.sort?.[0], filters.query());
          props.onTotal(page.total);
          setTotal(page.total);
          props.onError(null);
          return { data: page.traits, last_page: Math.max(1, Math.ceil(page.total / params.size)) };
        } catch (e) {
          props.onError(String((e as Error).message));
          throw e;
        }
      },
    });
    filters.attach(grid);
    grid.on("tableBuilt", () => { built = true; });
    grid.on("rowClick", (_event: UIEvent, row: RowComponent) => {
      props.onToggle(row.getData() as PrsTrait);
      row.reformat();
    });
  });

  // A settled search or another grouping reads the list again from its first page.
  createEffect(on(() => [props.query, props.groupBy], () => {
    if (grid && built) { props.onTotal(null); void grid.setData(); }
  }, { defer: true }));
  // A chip removed above, Select filtered or Clear: every loaded row shows its tick again.
  createEffect(on(() => props.chosen, () => {
    if (grid && built) for (const row of grid.getRows()) row.reformat();
  }, { defer: true }));
  onCleanup(() => grid?.destroy());

  return <div class="data-grid"><FilterBar filters={filters} total={total()} /><div class="score-picker-grid trait-picker-grid" ref={holder} /></div>;
}

import { createSignal, onCleanup, onMount, Show, type Accessor } from "solid-js";
import { TabulatorFull as Tabulator, type ColumnDefinition } from "tabulator-tables";
import { FilterBar, GridFilters, kindOf } from "./gridFilter";
import { headerSortElement } from "./gridSort";
import "tabulator-tables/dist/css/tabulator_simple.min.css";
import type { TableAsk, TablePage } from "../api/client";

/** One cell as text: lists joined, objects as JSON, a missing value empty. */
export function cellText(value: unknown): string {
  if (value === null || value === undefined) return "";
  // A float32 column comes through JSON as 22.100000381469727: seven significant digits are what it holds.
  if (typeof value === "number" && !Number.isInteger(value)) return String(Number(value.toPrecision(7)));
  if (Array.isArray(value)) return value.map(cellText).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** Whether the window is wider than 600 px, where large tables are grids; under it they are cards, as in the report. */
export function useWide(): Accessor<boolean> {
  const query = window.matchMedia("(min-width: 601px)");
  const [wide, setWide] = createSignal(query.matches);
  const follow = (e: MediaQueryListEvent) => setWide(e.matches);
  query.addEventListener("change", follow);
  onCleanup(() => query.removeEventListener("change", follow));
  return wide;
}

const NUMERIC = /^(u?int|float|decimal)/i;

/** A large table file in Tabulator (6.7.1, the version the comparison report draws with; Anton, 2026-12-24: "let's
 * rebuild large tables to tabulator"). Remote mode: every page, sort and filter is asked of the server through `load`,
 * so a table of millions of rows never comes to the browser whole. Columns resize, the first stays in place while
 * the rest scroll sideways, and the header says each column's type. The columns come from the first page. */
export function DataGrid(props: { load: (ask: TableAsk) => Promise<TablePage>; label: string; pageSize: number; main?: (columns: string[]) => string[] }) {
  let holder!: HTMLDivElement;
  let grid: Tabulator | undefined;
  const [error, setError] = createSignal<string | null>(null);
  const [total, setTotal] = createSignal<number | null>(null);
  const [all, setAll] = createSignal<number | null>(null);
  const [split, setSplit] = createSignal<{ main: number; all: number } | null>(null);
  const [whole, setWhole] = createSignal(false);
  let rest: string[] = [];
  const filters = new GridFilters(() => { if (grid) void grid.setData(); });
  const showAll = (on: boolean) => {
    setWhole(on);
    grid?.blockRedraw();
    for (const field of rest) { if (on) grid?.showColumn(field); else grid?.hideColumn(field); }
    grid?.restoreRedraw();
  };

  onMount(async () => {
    let first: TablePage;
    try {
      first = await props.load({ offset: 0, limit: props.pageSize, sort: null, descending: false });
    } catch (e) {
      setError(String((e as Error).message));
      return;
    }
    setTotal(first.total);
    // A server that filters says how many rows there were before; without that, no funnel is offered.
    const canFilter = first.unfiltered_total !== undefined;
    setAll(first.unfiltered_total ?? null);
    const names = first.columns.map((c) => c.name);
    const main = props.main?.(names) ?? [];
    const ordered = main.length === 0 ? first.columns
      : [...main.flatMap((n) => first.columns.filter((c) => c.name === n)), ...first.columns.filter((c) => !main.includes(c.name))];
    if (main.length > 0 && main.length < names.length) {
      rest = names.filter((n) => !main.includes(n)).map((n) => n.replaceAll(".", "․"));
      setSplit({ main: main.length, all: names.length });
    }
    const plain: ColumnDefinition[] = ordered.map((column, i) => ({
      // The install name of the module is said above the table; its own rsID column is named in words.
      title: main[0] === column.name && column.name.startsWith("rsid_") ? "rsID in the module" : column.name,
      field: column.name,
      headerTooltip: `${column.name} (${column.dtype})`,
      hozAlign: NUMERIC.test(column.dtype) ? "right" : "left",
      frozen: i === 0,
      // Widths are fitted to the first page; a sort can bring a genome position of nine digits into a column fitted to six.
      minWidth: NUMERIC.test(column.dtype) ? 105 : 70,
      maxInitialWidth: 320,
      formatter: (cell) => {
        const text = cellText(cell.getValue());
        cell.getElement().title = text;
        return text;
      },
      // A row's fields are read by name; a column named with a dot would otherwise be read as a nested path.
      ...(column.name.includes(".") ? { field: column.name.replaceAll(".", "․") } : {}),
      visible: main.length === 0 || main.includes(column.name),
    }));
    const columns = plain.map((def, i) => { const c = ordered[i]; return canFilter && c ? filters.column(def, kindOf(c.dtype), c.name) : def; });
    const dotted = first.columns.filter((c) => c.name.includes(".")).map((c) => c.name);
    const rename = (rows: Record<string, unknown>[]) => dotted.length === 0 ? rows : rows.map((row) => {
      const copy = { ...row };
      for (const name of dotted) { copy[name.replaceAll(".", "․")] = copy[name]; delete copy[name]; }
      return copy;
    });
    const fieldToName = new Map(first.columns.map((c) => [c.name.replaceAll(".", "․"), c.name]));
    let firstUsed = false;
    grid = new Tabulator(holder, {
      columns,
      layout: "fitDataStretch",
      height: "440px",
      placeholder: "No rows",
      pagination: true,
      paginationMode: "remote",
      paginationSize: props.pageSize,
      paginationCounter: (_size: number, _rows: number, page: number, totalRows: number) => {
        const from = totalRows === 0 ? 0 : (page - 1) * props.pageSize + 1;
        const to = Math.min(page * props.pageSize, totalRows);
        return `Rows ${from.toLocaleString()} to ${to.toLocaleString()} of ${totalRows.toLocaleString()}`;
      },
      paginationButtonCount: 5,
      sortMode: "remote",
      columnDefaults: { resizable: true, headerSortTristate: true },
      headerSortElement,
      ajaxURL: "remote",
      ajaxRequestFunc: async (_url: string, _config: unknown, params: { page: number; size: number; sort?: { field: string; dir: string }[] }) => {
        const sorter = params.sort?.[0];
        const ask: TableAsk = {
          offset: (params.page - 1) * params.size,
          limit: params.size,
          sort: sorter ? fieldToName.get(sorter.field) ?? sorter.field : null,
          descending: sorter?.dir === "desc",
          filters: filters.query(),
        };
        const page = !firstUsed && ask.offset === 0 && ask.sort === null && ask.filters?.length === 0 ? first : await props.load(ask);
        firstUsed = true;
        setTotal(page.total);
        setError(null);
        return {
          data: rename(page.rows),
          last_page: Math.max(1, Math.ceil(page.total / params.size)),
          last_row: page.total,
        };
      },
    });
    filters.attach(grid);
    grid.on("dataLoadError", (e: unknown) => setError(String((e as Error)?.message ?? e)));
  });
  onCleanup(() => grid?.destroy());

  return (
    <div class="data-grid" aria-label={props.label}>
      <Show when={error()}>
        <div class="ui negative message">The table could not be read: {error()}</div>
      </Show>
      <Show when={total() === null && !error()}>
        <p class="muted"><i class="notched circle loading icon" />Reading the table…</p>
      </Show>
      <Show when={split()}>
        {(s) => (
          <button type="button" class="ui mini basic button grid-columns" aria-pressed={whole()} onClick={() => showAll(!whole())}>
            <i class="columns icon" aria-hidden="true" />{whole() ? `Show the ${s().main} main columns` : `Show all ${s().all} columns`}
          </button>
        )}
      </Show>
      <FilterBar filters={filters} total={total()} all={all()} />
      <div ref={holder} classList={{ hidden: !!error() }} />
    </div>
  );
}

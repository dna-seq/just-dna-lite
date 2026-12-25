import { createSignal, onCleanup, onMount, Show, type Accessor } from "solid-js";
import { TabulatorFull as Tabulator, type ColumnDefinition } from "tabulator-tables";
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
 * rebuild large tables to tabulator"). Remote mode: every page and every sort is asked of the server through `load`,
 * so a table of millions of rows never comes to the browser whole. Columns resize, the first stays in place while
 * the rest scroll sideways, and the header says each column's type. The columns come from the first page. */
export function DataGrid(props: { load: (ask: TableAsk) => Promise<TablePage>; label: string; pageSize: number }) {
  let holder!: HTMLDivElement;
  let grid: Tabulator | undefined;
  const [error, setError] = createSignal<string | null>(null);
  const [total, setTotal] = createSignal<number | null>(null);

  onMount(async () => {
    let first: TablePage;
    try {
      first = await props.load({ offset: 0, limit: props.pageSize, sort: null, descending: false });
    } catch (e) {
      setError(String((e as Error).message));
      return;
    }
    setTotal(first.total);
    const columns: ColumnDefinition[] = first.columns.map((column, i) => ({
      title: column.name,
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
    }));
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
        };
        const page = !firstUsed && ask.offset === 0 && ask.sort === null ? first : await props.load(ask);
        firstUsed = true;
        setTotal(page.total);
        return {
          data: rename(page.rows),
          last_page: Math.max(1, Math.ceil(page.total / params.size)),
          last_row: page.total,
        };
      },
    });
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
      <div ref={holder} classList={{ hidden: !!error() }} />
    </div>
  );
}

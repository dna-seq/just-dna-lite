import { createEffect, createSignal, onCleanup, onMount } from "solid-js";
import { render } from "solid-js/web";
import { TabulatorFull as Tabulator, type ColumnDefinition, type RowComponent } from "tabulator-tables";
import { FilterBar, GridFilters } from "./gridFilter";
import { headerSortElement } from "./gridSort";
import "tabulator-tables/dist/css/tabulator_simple.min.css";
import type { CohortPrsScore, PrsCell, VegaLiteSpec } from "../api/client";
import { ExplainScore } from "./ExplainScore";
import { TraitChart } from "./PrsByTrait";

const escape = (text: string): string =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);

/** One person's result as the plain table shows it (`PrsResult` in CohortPrs.tsx): a bar to the percentile with the
 * number, or the reason there is none, never an empty or zero bar. */
function cellHtml(cell: PrsCell | null | undefined, notReady: string | undefined, ordinal: (n: number) => string): string {
  if (notReady) return `<small class="muted" title="${escape(notReady)}">Not ready: ${escape(notReady)}</small>`;
  if (cell === null || cell === undefined) return `<small class="muted">Not scored yet</small>`;
  if (cell.source === "not_for_species") return `<small class="muted" title="${escape(cell.reason ?? "")}">No scores for this species</small>`;
  if (cell.percentile === null) {
    return `<small class="prs-caveat" title="${escape(cell.caveat)}"><i class="info circle icon" aria-hidden="true"></i>No population percentile yet</small>`;
  }
  const p = cell.percentile;
  const title = `${ordinal(p)} percentile against ${cell.ancestry || "the reference"}; ${((cell.match_rate ?? 0) * 100).toFixed(1)}% of the score's variants in the file`;
  const warn = cell.reliable === false || cell.caveat
    ? `<i class="orange exclamation triangle icon" aria-label="${escape(cell.caveat || "less reliable")}"></i>` : "";
  return `<span class="prs-cell" title="${escape(title)}${cell.caveat ? escape(`. ${cell.caveat}`) : ""}"><span class="prs-bar"><span class="prs-bar-fill" style="width:${Math.max(2, Math.min(100, p))}%"></span></span><b>${ordinal(p)}</b>${warn}</span>`;
}

/** The By score table in Tabulator (Anton, 2026-12-24: "let's rebuild large tables to tabulator"; the lead's scope
 * 654797111): one row per score, the trait frozen at the left, a column per person whose header click sorts by their
 * percentile (a score with no percentile last), the ticks the tab's own selection. The rows are all in the browser
 * already, so it sorts and pages there. */
export function PrsScoreGrid(props: {
  scores: CohortPrsScore[];
  members: string[];
  label: (id: string) => string;
  notReady: Record<string, string>;
  ordinal: (n: number) => string;
  canScore: boolean;
  selected: Set<string>;
  onSelect: (ids: Set<string>) => void;
  chart: (pgsIds: string[]) => Promise<VegaLiteSpec>;
}) {
  let holder!: HTMLDivElement;
  let grid: Tabulator | undefined;
  let built = false;
  let syncing = false;
  // A row clicked opens the score's distribution chart under itself (Anton, 2026-12-24: "rendering of the
  // distributions, same as in reports, and it must be interactive"); a second click closes it.
  const open = new Map<string, { panel: HTMLElement; dispose: () => void; watch: ResizeObserver }>();
  const closeChart = (id: string) => {
    const shown = open.get(id);
    if (!shown) return;
    shown.watch.disconnect();
    shown.dispose();
    shown.panel.remove();
    open.delete(id);
    grid?.redraw();
  };

  const rows = () => props.scores.map((score) => {
    const row: Record<string, unknown> = {
      pgs_id: score.pgs_id,
      trait: score.trait || score.pgs_id,
      means: score.higher_percentile_means,
      curation: score.curation_status,
    };
    props.members.forEach((id, i) => {
      const cell = score.results[id];
      row[`p${i}`] = cell?.percentile ?? null;
      row[`c${i}`] = cell ?? null;
    });
    return row;
  });

  const placeTicks = () => {
    if (!grid || !built || !props.canScore) return;
    syncing = true;
    const want = props.selected;
    for (const row of grid.getRows()) {
      const ticked = want.has(String(row.getData().pgs_id));
      if (ticked !== row.isSelected()) (ticked ? row.select() : row.deselect());
    }
    syncing = false;
  };

  // Every score is in the page, so its filters run here, over all of them.
  const [kept, setKept] = createSignal<number | null>(null);
  const filters = new GridFilters(() => {
    if (!grid || !built) return;
    for (const id of [...open.keys()]) closeChart(id);
    grid.setFilter((row: Record<string, unknown>) => filters.keeps(row));
    setKept(grid.getDataCount("active"));
  });

  onMount(() => {
    const columns: ColumnDefinition[] = [];
    if (props.canScore) {
      columns.push({ title: "", formatter: "rowSelection", titleFormatter: "rowSelection", titleFormatterParams: { rowRange: "active" }, headerSort: false, frozen: true, hozAlign: "center", headerHozAlign: "center", width: 44, resizable: false });
    }
    columns.push({
      title: "Trait", field: "trait", frozen: true, minWidth: 190, widthGrow: 2, headerTooltip: "The score's trait and its PGS Catalog id",
      formatter: (cell) => {
        const d = cell.getRow().getData();
        return `<div class="prs-grid-trait"><b>${escape(String(d.trait))}</b></div><a class="muted" href="https://www.pgscatalog.org/score/${escape(String(d.pgs_id))}/" target="_blank" rel="noopener">${escape(String(d.pgs_id))}</a>`;
      },
    });
    columns.push({
      title: "Higher score means", field: "means", minWidth: 160, widthGrow: 2,
      headerTooltip: "What a higher percentile means, from just-prs's reviewed curation",
      formatter: (cell) => {
        const d = cell.getRow().getData();
        return d.means ? escape(String(d.means)) : `<small class="muted" title="${escape(String(d.curation ?? ""))}">Direction not reviewed yet</small>`;
      },
    });
    props.members.forEach((id, i) => {
      columns.push({
        title: props.label(id), field: `p${i}`, minWidth: 170, headerTooltip: `${props.label(id)}: percentile within their own reference group; a click sorts by it`,
        sorter: (a, b) => (a ?? -1) - (b ?? -1),
        formatter: (cell) => cellHtml(cell.getRow().getData()[`c${i}`] as PrsCell | null, props.notReady[id], props.ordinal),
      });
    });
    grid = new Tabulator(holder, {
      data: rows(),
      index: "pgs_id",
      columns: columns.map((c) => (c.field ? filters.column(c, /^p\d+$/.test(c.field) ? "number" : "text") : c)),
      layout: "fitColumns",
      height: props.scores.length > 14 ? "560px" : undefined,
      placeholder: "No score matches",
      selectableRows: props.canScore ? "highlight" as unknown as boolean : false,
      // Every row in the page, never recycled while scrolling: a row's opened chart lives inside it.
      renderVertical: "basic",
      columnDefaults: { resizable: true, vertAlign: "middle" },
      initialSort: [{ column: "trait", dir: "asc" }],
      headerSortElement,
    });
    filters.attach(grid);
    grid.on("tableBuilt", () => { built = true; placeTicks(); });
    grid.on("rowClick", (event: UIEvent, row: RowComponent) => {
      const target = event.target as HTMLElement;
      if (target.closest("a, input, button, select, .tabulator-row-header") || target.closest(".prs-row-chart")) return;
      const cellField = target.closest(".tabulator-cell")?.getAttribute("tabulator-field");
      if (cellField === null || cellField === undefined) return;
      const id = String(row.getData().pgs_id);
      if (open.has(id)) { closeChart(id); return; }
      const panel = document.createElement("div");
      panel.className = "prs-row-chart";
      row.getElement().appendChild(panel);
      const dispose = render(() => <>
        <TraitChart pgsIds={[id]} chart={props.chart} />
        <ExplainScore scores={props.scores.filter((s) => s.pgs_id === id)} members={props.members} label={props.label} />
      </>, panel);
      // The grid measures its rows once; a chart drawn later in a row is measured again as it grows.
      const watch = new ResizeObserver(() => grid?.redraw());
      watch.observe(panel);
      open.set(id, { panel, dispose, watch });
    });
    grid.on("rowSelectionChanged", (data: Record<string, unknown>[], _rows: RowComponent[]) => {
      if (syncing) return;
      // Ticks on scores a search hides stay ticked: only the rows shown are read from the grid.
      const shown = new Set(props.scores.map((score) => score.pgs_id));
      const next = new Set([...props.selected].filter((id) => !shown.has(id)));
      for (const d of data) next.add(String(d.pgs_id));
      props.onSelect(next);
    });
  });

  // A search or a new score replaces the rows; the ticks are placed again from the tab's own selection.
  createEffect(() => {
    const data = rows();
    if (grid && built) {
      for (const id of [...open.keys()]) closeChart(id);
      syncing = true;
      void grid.replaceData(data).then(() => { syncing = false; placeTicks(); if (filters.shown().length > 0) setKept(grid?.getDataCount("active") ?? null); });
    }
  });
  createEffect(() => { void props.selected; placeTicks(); });
  onCleanup(() => { for (const id of [...open.keys()]) closeChart(id); grid?.destroy(); });

  return <div class="data-grid"><FilterBar filters={filters} total={kept()} all={props.scores.length} /><div class="prs-score-grid" ref={holder} /></div>;
}

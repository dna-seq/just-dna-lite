import { createResource, createSignal, For, Match, onCleanup, Show, Switch } from "solid-js";
import { cellText, DataGrid, useWide } from "./DataGrid";
import { FilterBar, GridFilters, kindOf } from "./gridFilter";
import {
  ApiError,
  exportVcf,
  followJob,
  inputPreview,
  listOutputs,
  tablePage,
  type OutputFile,
  type SampleInfo,
  type TableAsk,
  type TablePage,
} from "../api/client";

const PAGE = 25;
// A grid scrolls, and a hundred rows are nothing on a good connection (Anton, 2026-12-25); a card list stays short.
const GRID_PAGE = 100;
const whenFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const size = (bytes: number): string => (bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.ceil(bytes / 1e3))} kB`);
const count = (n: number | null | undefined): string => (n === null || n === undefined ? "not recorded" : n.toLocaleString());

/** A table file: Tabulator on a screen wider than 600 px, a card per row on a phone (the lead's scope for Tabulator,
 * 2026-12-24: small screens keep cards, as the report does). */
export function FileTable(props: { load: (ask: TableAsk) => Promise<TablePage>; label: string; main?: (columns: string[]) => string[] }) {
  const wide = useWide();
  return (
    <Show when={wide()} fallback={<PagedTable load={props.load} label={props.label} />}>
      <DataGrid load={props.load} label={props.label} pageSize={GRID_PAGE} main={props.main} />
    </Show>
  );
}

/** A table file, a page at a time: click a column to sort by it (the server sorts), Previous and Next to page. */
export function PagedTable(props: { load: (ask: TableAsk) => Promise<TablePage>; label: string }) {
  const [ask, setAsk] = createSignal<TableAsk>({ offset: 0, limit: PAGE, sort: null, descending: false });
  const [page] = createResource(ask, props.load);
  const shown = () => (page.error ? undefined : page.latest);
  // A phone's cards have no column heads for a funnel: a list names the columns, and the chosen one's form opens here.
  const filters = new GridFilters(() => setAsk({ ...ask(), offset: 0, filters: filters.query() }));
  const [filtering, setFiltering] = createSignal<{ name: string; dtype: string } | null>(null);
  const sortBy = (column: string) => {
    const now = ask();
    setAsk({ ...now, offset: 0, sort: column, descending: now.sort === column ? !now.descending : false });
  };
  return (
    <div class="paged-table" aria-label={props.label}>
      <Show when={shown()?.unfiltered_total !== undefined}>
        <label class="paged-table-sort">
          Filter by{" "}
          <select value={filtering()?.name ?? ""} onChange={(e) => setFiltering(shown()?.columns.find((c) => c.name === e.currentTarget.value) ?? null)}>
            <option value="">choose a column</option>
            <For each={shown()?.columns.map((c) => c.name)}>{(name) => <option value={name} selected={filtering()?.name === name}>{name}</option>}</For>
          </select>
        </label>
        <Show when={filtering()} keyed>
          {(column) => <div class="paged-table-filter">{filters.inline(column.name, column.name, kindOf(column.dtype), () => setFiltering(null))}</div>}
        </Show>
      </Show>
      <FilterBar filters={filters} total={page.loading ? null : shown()?.total ?? null} all={shown()?.unfiltered_total ?? null} />
      <Switch>
        <Match when={page.error}>
          <div class="ui negative message">The table could not be read: {String(page.error?.message)}</div>
        </Match>
        <Match when={shown() === undefined}>
          <p class="muted"><i class="notched circle loading icon" />Reading the table…</p>
        </Match>
        <Match when={shown()}>
          {(t) => (
            <>
              <label class="paged-table-sort">
                Sort by{" "}
                <select value={ask().sort ?? ""} onChange={(e) => {
                  const column = e.currentTarget.value;
                  setAsk({ ...ask(), offset: 0, sort: column === "" ? null : column, descending: false });
                }}>
                  <option value="" selected={ask().sort === null}>file order</option>
                  <For each={t().columns}>{(column) => <option value={column.name} selected={ask().sort === column.name}>{column.name}</option>}</For>
                </select>
                <Show when={ask().sort !== null}>
                  <button type="button" class="ui mini basic button" onClick={() => setAsk({ ...ask(), offset: 0, descending: !ask().descending })}>
                    {ask().descending ? "Largest first" : "Smallest first"}
                  </button>
                </Show>
              </label>
              <div class="paged-table-scroll" classList={{ loading: page.loading }}>
                <table class="ui very basic compact small unstackable table">
                  <thead>
                    <tr>
                      <For each={t().columns}>
                        {(column) => (
                          <th title={column.dtype}>
                            <button type="button" class="sort-button" onClick={() => sortBy(column.name)}>
                              {column.name}
                              <Show when={ask().sort === column.name}>
                                <i class={`caret ${ask().descending ? "down" : "up"} icon`} aria-hidden="true" />
                              </Show>
                            </button>
                          </th>
                        )}
                      </For>
                    </tr>
                  </thead>
                  <tbody>
                    <For each={t().rows}>
                      {(row) => <tr><For each={t().columns}>{(column) => <td data-label={column.name} title={cellText(row[column.name])}>{cellText(row[column.name])}</td>}</For></tr>}
                    </For>
                  </tbody>
                </table>
              </div>
              <Show when={t().total === 0}><p class="muted">No rows.</p></Show>
              <div class="paged-table-foot">
                <button type="button" class="ui mini basic button" disabled={t().offset === 0 || page.loading}
                        onClick={() => setAsk({ ...ask(), offset: Math.max(0, t().offset - PAGE) })}>Previous</button>
                <span class="muted">
                  Rows {t().total === 0 ? 0 : (t().offset + 1).toLocaleString()} to {(t().offset + t().rows.length).toLocaleString()} of {t().total.toLocaleString()}
                </span>
                <button type="button" class="ui mini basic button" disabled={t().offset + t().rows.length >= t().total || page.loading}
                        onClick={() => setAsk({ ...ask(), offset: t().offset + PAGE })}>Next</button>
              </div>
            </>
          )}
        </Match>
      </Switch>
    </div>
  );
}

/** The Files tab's data: the input file as it was read, with what the quality filter kept and dropped, then every
 * data file the runs wrote, each to download or look into, and the export to VCF (Anton, 2026-12-22: the old app's
 * data files, table preview, VCF export and input preview were missing here). */
export function SampleFiles(props: { sample: SampleInfo; readOnly: boolean }) {
  const [outputs, { refetch }] = createResource(() => props.sample, listOutputs);
  const files = () => (outputs.error ? undefined : outputs.latest);
  const [open, setOpen] = createSignal<string | null>(null);
  const [showInput, setShowInput] = createSignal(false);
  const [showDropped, setShowDropped] = createSignal(false);
  const [summary] = createResource(() => props.sample, (sample) => inputPreview(sample, { offset: 0, limit: 1, sort: null, descending: false }));
  const input = () => (summary.error ? undefined : summary.latest);
  const [exporting, setExporting] = createSignal(false);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  // The export is a job in a worker (the lead's 595fbd4, after the combined file took 48 GB inside the API): it is
  // started, followed to its end, and the list read again. The combined file takes a few minutes on a whole genome.
  let stopFollowing: (() => void) | undefined;
  onCleanup(() => stopFollowing?.());
  const doExport = async (combined: boolean) => {
    setExporting(true);
    setNote({ kind: "positive", text: combined ? "Writing one combined VCF: a few minutes on a whole genome. It shows in the list when it is written, and on the Analysis runs tab meanwhile." : "Writing a VCF per module…" });
    try {
      const job = await exportVcf(props.sample, "gz", combined);
      stopFollowing = followJob(job.job_id, () => undefined, (last) => {
        setExporting(false);
        if (last?.status === "succeeded") {
          setNote({ kind: "positive", text: `The VCF export is written. ${combined ? "The combined file is" : "The files are"} in the list below.` });
          void refetch();
        } else {
          setNote({ kind: "negative", text: `The export ${last?.status ?? "stopped"}: ${last?.error ?? "no reason was given"}` });
        }
      });
    } catch (problem) {
      setExporting(false);
      setNote({ kind: "negative", text: `The export did not start: ${problem instanceof ApiError ? problem.message : String((problem as Error).message)}` });
    }
  };
  return (
    <div class="sample-files">
      <div class="list-heading">Your file, as it was read</div>
      <Switch>
        <Match when={summary.error}>
          <div class="ui negative message">The input could not be read: {String(summary.error?.message)}</div>
        </Match>
        <Match when={input() === undefined}>
          <p class="muted"><i class="notched circle loading icon" />Reading the input…</p>
        </Match>
        <Match when={input()}>
          {(i) => (
            <>
              <div class="filter-stats">
                <span class="ui basic label">In the file<div class="detail">{count(i().normalization?.rows_before_filter)}</div></span>
                <span class="ui green label">Kept<div class="detail">{count(i().normalization?.rows_after_filter)}</div></span>
                <span class="ui orange label" title="Records the quality filter left out: not PASS, too shallow or of low quality">
                  Dropped by the quality filter<div class="detail">{count(i().normalization?.rows_removed)}</div>
                </span>
              </div>
              <div class="files-actions">
                <button type="button" class="ui small basic button" aria-expanded={showInput()} onClick={() => setShowInput(!showInput())}>
                  <i class="table icon" aria-hidden="true" />{showInput() ? "Hide the kept records" : "Look at the kept records"}
                </button>
                <Show when={i().filtered_out_url}>
                  <button type="button" class="ui small basic button" aria-expanded={showDropped()} onClick={() => setShowDropped(!showDropped())}>
                    <i class="filter icon" aria-hidden="true" />{showDropped() ? "Hide the dropped positions" : "Look at the dropped positions"}
                  </button>
                </Show>
              </div>
              <Show when={showInput()}>
                <FileTable label="Kept records" load={(ask) => inputPreview(props.sample, ask).then((p) => p.table ?? { columns: [], rows: [], total: 0, offset: 0, limit: ask.limit, sort: null, descending: false })} />
              </Show>
              <Show when={showDropped() && i().filtered_out_url}>
                <FileTable label="Dropped positions" load={(ask) => tablePage(i().filtered_out_url ?? "", ask)} />
              </Show>
            </>
          )}
        </Match>
      </Switch>

      <div class="list-heading files-heading">
        <span class="files-title">Data files <Show when={files()}>{(list) => <span class="ui mini circular label">{list().length}</span>}</Show></span>
        <span class="spacer" />
        <Show when={!props.readOnly && (files()?.length ?? 0) > 0}>
          <button type="button" class="ui small basic button" classList={{ loading: exporting() }} disabled={exporting()}
                  title="One VCF per module, with the module's columns in INFO" onClick={() => void doExport(false)}>
            <i class="file export icon" aria-hidden="true" />Export to VCF, one per module
          </button>
          <button type="button" class="ui small basic button" disabled={exporting()}
                  title="One VCF holding every record of the file with every module's columns; a few minutes on a whole genome" onClick={() => void doExport(true)}>
            <i class="file export icon" aria-hidden="true" />Export one combined VCF
          </button>
        </Show>
      </div>
      <Show when={note()}>{(n) => <div class={`ui ${n().kind} message`}>{n().text}</div>}</Show>
      <Switch>
        <Match when={outputs.error}>
          <div class="ui negative message">The data files could not be read: {String(outputs.error?.message)}</div>
        </Match>
        <Match when={files() === undefined}>
          <p class="muted"><i class="notched circle loading icon" />Reading the data files…</p>
        </Match>
        <Match when={files()?.length === 0}>
          <p class="muted">No data file yet: an analysis writes one per module.</p>
        </Match>
        <Match when={files()}>
          {(list) => (
            <ul class="file-list">
              <For each={list()}>
                {(file: OutputFile) => (
                  <li class="file-row">
                    <div class="file-row-top">
                      <i class={`large ${file.name.includes(".vcf") ? "teal dna" : "blue table"} icon`} aria-hidden="true" />
                      <div class="file-name">
                        <b>{file.name}</b>
                        <small class="muted">{file.kind}{file.module ? ` · ${file.module}` : ""} · {size(file.size_bytes)} · {whenFormat.format(new Date(file.modified_at))}</small>
                      </div>
                      <Show when={file.table_url}>
                        <button type="button" class="ui mini basic button" aria-expanded={open() === file.name}
                                onClick={() => setOpen(open() === file.name ? null : file.name)}>
                          <i class="table icon" aria-hidden="true" />{open() === file.name ? "Hide" : "Look inside"}
                        </button>
                      </Show>
                      <a class="ui mini basic teal button" href={file.url} download={file.name}>
                        <i class="download icon" aria-hidden="true" />Download
                      </a>
                    </div>
                    <Show when={open() === file.name && file.table_url}>
                      <FileTable label={file.name} load={(ask) => tablePage(file.table_url ?? "", ask)} />
                    </Show>
                  </li>
                )}
              </For>
            </ul>
          )}
        </Match>
      </Switch>
    </div>
  );
}

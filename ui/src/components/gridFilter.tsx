import { createSignal, For, Show } from "solid-js";
import type { ColumnDefinition, Tabulator } from "tabulator-tables";

/** What a column's filter form asks: words to find, bounds, yes or no, one of a few values, or only whether it is filled. */
export type FilterKind = "text" | "number" | "integer" | "date" | "boolean" | "filled" | { choices: string[] };
type Op = "contains" | "eq" | "ge" | "le";
type Chosen = Partial<Record<Op, string>> & { cell?: "null" | "notnull" };

/** The form a table file's column gets, from the Polars type the API states. */
export function kindOf(dtype: string): FilterKind {
  if (/^(list|array)\((struct|list|array)/i.test(dtype) || /^(struct|binary|object|null)/i.test(dtype)) return "filled";
  if (/^u?int/i.test(dtype)) return "integer";
  if (/^(float|decimal)/i.test(dtype)) return "number";
  if (/^bool/i.test(dtype)) return "boolean";
  if (/^date$/i.test(dtype)) return "date";
  if (/^(datetime|time|duration)/i.test(dtype)) return "filled";
  return "text";
}

const WORDS: Record<Op, string> = { contains: "contains", eq: "is", ge: "at least", le: "at most" };
export interface ShownFilter { field: string; title: string; words: string }

/** The filters of one grid: a funnel in each column head opens a small form, and every change is asked of the server
 * (`filter=column:op:value`), so it holds for the whole table and never for the loaded rows alone (Anton, 2026-12-25). */
export class GridFilters {
  private chosen = new Map<string, Chosen>();
  private titles = new Map<string, string>();
  private grid: Tabulator | undefined;
  /** What the open form holds; it counts once applied (Apply, Enter or a click elsewhere), and Escape drops it. A list
   * that reloads at each letter would move under the form and close it. */
  private draft: { column: string; chosen: Chosen } | undefined;
  private signal = createSignal<ShownFilter[]>([]);
  /** The filters in force, for the bar above the grid. */
  readonly shown = this.signal[0];

  constructor(private changed: () => void) {}

  attach(grid: Tabulator): void {
    this.grid = grid;
    grid.on("popupClosed", () => this.apply());
  }

  /** *def* with its funnel; *column* is the server's name for it. */
  column(def: ColumnDefinition, kind: FilterKind, column = String(def.field)): ColumnDefinition {
    this.titles.set(column, String(def.title));
    return {
      ...def,
      headerPopupIcon: `<i class="filter icon grid-filter" data-column="${column.replace(/[&"<>]/g, "")}" title="Filter by this column"></i>`,
      headerPopup: ((_e: unknown, _c: unknown, onRendered: (f: () => void) => void) => this.form(column, kind, onRendered)) as unknown as string,
    };
  }

  /** The same form standing in the page, for a phone's cards, which have no column heads. *close* takes it away. */
  inline(column: string, title: string, kind: FilterKind, close: () => void): HTMLElement {
    this.titles.set(column, title);
    return this.form(column, kind, (focus) => queueMicrotask(focus), close);
  }

  /** The filters as the API takes them. */
  query(): string[] {
    return [...this.chosen].flatMap(([column, c]) => [
      ...(["contains", "eq", "ge", "le"] as const).flatMap((op) => (c[op] ? [`${column}:${op}:${c[op]}`] : [])),
      ...(c.cell ? [`${column}:${c.cell}`] : []),
    ]);
  }

  /** Whether a row the page holds passes, for a grid whose whole data is in the page. */
  keeps(row: Record<string, unknown>): boolean {
    return [...this.chosen].every(([column, c]) => {
      const value = row[column];
      const empty = value === null || value === undefined || value === "";
      if (c.cell === "null") return empty;
      if (empty) return false;
      return (!c.contains || String(value).toLowerCase().includes(c.contains.toLowerCase())) && (!c.eq || String(value) === c.eq)
        && (!c.ge || Number(value) >= Number(c.ge)) && (!c.le || Number(value) <= Number(c.le));
    });
  }

  clear(column?: string): void {
    this.draft = undefined;
    if (column === undefined) this.chosen.clear(); else if (!this.chosen.delete(column)) return;
    this.show();
  }

  private apply(): void {
    const draft = this.draft;
    this.draft = undefined;
    if (!draft) return;
    const before = JSON.stringify(this.query());
    if (Object.values(draft.chosen).some(Boolean)) this.chosen.set(draft.column, draft.chosen); else this.chosen.delete(draft.column);
    if (JSON.stringify(this.query()) !== before) this.show();
  }

  /** Say the filters in force, on the heads and the bar, and ask the list again. */
  private show(): void {
    this.signal[1]([...this.chosen].map(([field, c]) => ({
      field, title: this.titles.get(field) ?? field,
      words: [...(["contains", "eq", "ge", "le"] as const).flatMap((op) => (c[op] ? [`${WORDS[op]} ${c[op]}`] : [])),
        ...(c.cell ? [c.cell === "null" ? "is empty" : "is filled"] : [])].join(", "),
    })));
    this.grid?.element.querySelectorAll<HTMLElement>(".grid-filter").forEach((icon) =>
      icon.classList.toggle("active", [...this.chosen.keys()].some((c) => c.replace(/[&"<>]/g, "") === icon.dataset.column)));
    this.changed();
  }

  private form(column: string, kind: FilterKind, onRendered: (f: () => void) => void,
    close: () => void = () => document.body.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }))): HTMLElement {
    const now = this.chosen.get(column) ?? {};
    const draft: Chosen = { ...now };
    this.draft = { column, chosen: draft };
    const form = document.createElement("form");
    form.className = "grid-filter-form";
    const head = document.createElement("b");
    head.textContent = this.titles.get(column) ?? column;
    form.append(head);
    form.addEventListener("submit", (e) => { e.preventDefault(); this.apply(); close(); });
    form.addEventListener("keydown", (e) => { if (e.key === "Escape") { this.draft = undefined; close(); } });
    const labelled = (text: string, control: HTMLElement) => {
      const label = document.createElement("label");
      label.append(text, control);
      form.append(label);
    };
    const input = (op: Op, text: string, type: string) => {
      const box = document.createElement("input");
      box.type = type;
      if (type === "number") box.step = kind === "integer" ? "1" : "any";
      box.value = now[op] ?? "";
      box.addEventListener("input", () => {
        const whole = kind === "integer" && box.value !== "" ? String(op === "ge" ? Math.ceil(Number(box.value)) : Math.floor(Number(box.value))) : box.value;
        draft[op] = whole.trim() || undefined;
      });
      labelled(text, box);
      return box;
    };
    const select = (key: Op | "cell", text: string, options: [string, string][]) => {
      const box = document.createElement("select");
      for (const [value, words] of options) box.add(new Option(words, value, false, (now[key] ?? "") === value));
      box.addEventListener("change", () => { draft[key] = (box.value || undefined) as never; });
      labelled(text, box);
    };
    let first: HTMLInputElement | undefined;
    if (kind === "text") { first = input("contains", "Contains", "text"); input("eq", "Is exactly", "text"); }
    else if (kind === "number" || kind === "integer" || kind === "date") {
      first = input("ge", "At least", kind === "date" ? "date" : "number");
      input("le", "At most", kind === "date" ? "date" : "number");
    } else if (kind === "boolean") select("eq", "Value", [["", "any"], ["true", "yes"], ["false", "no"]]);
    else if (kind !== "filled") select("eq", "Value", [["", "any"], ...kind.choices.map((c): [string, string] => [c, c])]);
    select("cell", "Cells", [["", "all"], ["notnull", "filled only"], ["null", "empty only"]]);
    const apply = document.createElement("button");
    apply.type = "submit";
    apply.className = "ui mini teal button";
    apply.textContent = "Apply";
    const clear = document.createElement("button");
    clear.type = "button";
    clear.className = "ui mini basic button";
    clear.textContent = "Clear";
    clear.addEventListener("click", () => { this.clear(column); close(); });
    const buttons = document.createElement("div");
    buttons.append(apply, clear);
    form.append(buttons);
    onRendered(() => first?.focus());
    return form;
  }
}

/** The filters in force above a grid, each removable, so a short list never looks like the whole one. */
export function FilterBar(props: { filters: GridFilters; total: number | null; all?: number | null }) {
  return (
    <Show when={props.filters.shown().length > 0}>
      <div class="grid-filter-bar" aria-live="polite">
        <span class="muted"><i class="filter icon" aria-hidden="true" />
          <Show when={props.total !== null} fallback="Filtering…">{props.total?.toLocaleString()} {props.total === 1 ? "row" : "rows"}{props.all ? ` of ${props.all.toLocaleString()}` : ""} where</Show>
        </span>
        <For each={props.filters.shown()}>
          {(f) => (
            <span class="ui small basic teal label">{f.title} {f.words}
              <i class="delete icon" role="button" aria-label={`Remove the filter on ${f.title}`} onClick={() => props.filters.clear(f.field)} />
            </span>
          )}
        </For>
        <button type="button" class="ui mini basic button" onClick={() => props.filters.clear()}>Clear all filters</button>
      </div>
    </Show>
  );
}

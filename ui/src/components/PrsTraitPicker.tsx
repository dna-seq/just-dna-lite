import { createResource, createSignal, For, onCleanup, Show } from "solid-js";
import { searchPrsTraits, type PrsTrait, type TraitGrouping } from "../api/client";
import { useWide } from "./DataGrid";
import { TraitPickerGrid, traitName } from "./TraitPickerGrid";

const PAGE = 50;
const counted = (n: number, noun: string): string => `${n.toLocaleString()} ${noun}${n === 1 ? "" : "s"}`;
const GROUPS: { key: TraitGrouping; label: string; hint: string }[] = [
  { key: "concept", label: "Curated concept", hint: "Scores that mean the same thing, under one plain name" },
  { key: "ontology", label: "Mapped trait", hint: "The ontology term each score is mapped to" },
  { key: "reported", label: "Reported trait", hint: "The trait as each study named it" },
];

/** Choose polygenic scores by trait, as the old app's trait table does (Anton, 2026-12-22: "in old you could just
 * select prs by trait ... we had a nice datagrid for selection"): a search over trait names and their synonyms (night
 * owl finds chronotype), a tick per trait, the grouping the old table offers, Select filtered and Clear; the chosen
 * traits' scores are computed for everyone (`GET /api/prs/traits`). */
export function PrsTraitPicker(props: { running: boolean; who: string; onScore: (ids: string[]) => void }) {
  const [typed, setTyped] = createSignal("");
  const [query, setQuery] = createSignal("");
  const [groupBy, setGroupBy] = createSignal<TraitGrouping>("concept");
  const [limit, setLimit] = createSignal(PAGE);
  const [chosen, setChosen] = createSignal<ReadonlyMap<string, PrsTrait>>(new Map());
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));
  // Over 600 px the list is a grid that loads as it scrolls (`TraitPickerGrid`); on a phone, the plain table.
  const wide = useWide();
  const [gridTotal, setGridTotal] = createSignal<number | null>(null);
  const [gridFilters, setGridFilters] = createSignal<string[]>([]);
  const [gridError, setGridError] = createSignal<string | null>(null);
  const [page] = createResource(() => (wide() ? false : { q: query(), g: groupBy(), limit: limit() }), (k) => searchPrsTraits(k.q, k.g, k.limit, 0));
  const shown = () => (page.error ? undefined : page.latest);
  const rows = () => shown()?.traits ?? [];
  const total = () => (wide() ? gridTotal() : (shown()?.total ?? null));
  const [selecting, setSelecting] = createSignal(false);
  /** Every trait the search matches, not only those loaded (the grid loads 50 at a time). */
  const selectFiltered = async () => {
    const n = total();
    if (!n) return;
    setSelecting(true);
    try {
      const next = new Map(chosen());
      // The route serves at most 500 at a time, and the whole catalog holds more traits than that.
      for (let offset = 0; offset < n; offset += 500) {
        for (const t of (await searchPrsTraits(query(), groupBy(), 500, offset, undefined, wide() ? gridFilters() : [])).traits) next.set(t.trait, t);
      }
      setChosen(next);
    } catch (e) {
      setGridError(String((e as Error).message));
    } finally {
      setSelecting(false);
    }
  };
  const toggle = (trait: PrsTrait) => {
    const next = new Map(chosen());
    if (!next.delete(trait.trait)) next.set(trait.trait, trait);
    setChosen(next);
  };
  const ids = () => [...new Set([...chosen().values()].flatMap((t) => t.pgs_ids))];
  return (
    <div class="ui segment score-picker trait-picker">
      <div class="picker-head">
        <b>Choose traits</b>
        <div class="ui small icon input">
          <input type="search" placeholder="Search any trait name or synonym, e.g. night owl, bad cholesterol" aria-label="Search the traits"
                 value={typed()} onInput={(event) => {
                   const value = event.currentTarget.value;
                   setTyped(value);
                   clearTimeout(timer);
                   timer = setTimeout(() => { setQuery(value.trim()); setLimit(PAGE); }, 300);
                 }} />
          <i class="search icon" aria-hidden="true" />
        </div>
        <span class="muted">
          <Show when={total() !== null} fallback="Reading the traits…">{counted(total()!, "trait")}{gridFilters().length > 0 && wide() ? " after filters" : ""}{query() ? ` ${total() === 1 ? "matches" : "match"} “${query()}”` : ""}</Show>
        </span>
        <span class="spacer" />
        <button type="button" class="ui teal button" disabled={chosen().size === 0 || props.running}
                onClick={() => { props.onScore(ids()); setChosen(new Map()); }}>
          <i class="calculator icon" aria-hidden="true" />
          Score {chosen().size || ""} {chosen().size === 1 ? "trait" : "traits"} ({counted(ids().length, "score")}) for {props.who}
        </button>
      </div>
      <div class="trait-picker-tools">
        <span class="muted">Group by</span>
        <div class="ui mini buttons" role="group" aria-label="Group traits by">
          <For each={GROUPS}>
            {(g) => (
              <button type="button" class="ui button" classList={{ teal: groupBy() === g.key }} title={g.hint} aria-pressed={groupBy() === g.key}
                      onClick={() => { setGroupBy(g.key); setLimit(PAGE); setChosen(new Map()); }}>{g.label}</button>
            )}
          </For>
        </div>
        <button type="button" class="ui mini basic button" classList={{ loading: selecting() }} disabled={!total() || selecting()}
                title="Tick every trait the search and the filters leave"
                onClick={() => void selectFiltered()}>
          <i class="tasks icon" aria-hidden="true" />Select filtered
        </button>
        <button type="button" class="ui mini basic button" disabled={chosen().size === 0} onClick={() => setChosen(new Map())}>Clear selection</button>
      </div>
      <Show when={chosen().size > 0}>
        <div class="picker-chosen">
          <For each={[...chosen().values()]}>
            {(trait) => (
              <span class="ui small teal label">{traitName(trait.trait)} <small>{counted(trait.n_scores, "score")}</small>
                <i class="delete icon" role="button" aria-label={`Unchoose ${trait.trait}`} onClick={() => toggle(trait)} />
              </span>
            )}
          </For>
        </div>
      </Show>
      <Show when={wide() ? gridError() : page.error}>
        <div class="ui negative message">The traits could not be read: {wide() ? gridError() : String(page.error?.message)}</div>
      </Show>
      <Show when={wide()}>
        <TraitPickerGrid query={query()} groupBy={groupBy()} chosen={chosen()} onToggle={toggle} onTotal={setGridTotal} onFilters={setGridFilters} onError={setGridError} />
      </Show>
      <Show when={!wide()}>
      <div class="picker-table-wrap">
        <table class="ui very basic compact selectable table picker-table">
          <thead><tr><th class="tick" /><th>Trait</th><th>Also known as</th><th>Scores</th><th>With a percentile</th></tr></thead>
          <tbody>
            <For each={rows()}>
              {(trait) => (
                <tr classList={{ ticked: chosen().has(trait.trait) }} onClick={() => toggle(trait)}>
                  <td class="tick">
                    <input type="checkbox" aria-label={`Choose ${trait.trait}`} checked={chosen().has(trait.trait)}
                           onClick={(event) => event.stopPropagation()} onChange={() => toggle(trait)} />
                  </td>
                  <td><b>{traitName(trait.trait)}</b></td>
                  <td class="also-known" title={trait.also_known_as}>{trait.also_known_as}</td>
                  <td>{trait.n_scores}</td>
                  <td>{trait.n_with_percentile}</td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={(shown()?.total ?? 0) > rows().length}>
        <button type="button" class="ui mini basic button" onClick={() => setLimit(limit() + PAGE)}>Show {PAGE} more</button>
      </Show>
      </Show>
    </div>
  );
}

import { createMemo, createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { listOutputs, tablePage, type OutputFile, type SampleInfo } from "../api/client";
import { FileTable } from "./SampleFiles";

const KIND_WORDS: Record<string, string> = {
  weights: "variants", phenotypes: "gene types", annotations: "annotations", studies: "studies", ensembl: "Ensembl annotation",
};
// The columns a reader looks for first, of the sixty or so a module's table holds; the module's own rsID leads.
const MAIN = ["rsid", "chrom", "start", "ref", "alt", "GT", "genotype", "genotype_evidence", "conclusion", "direction", "clin_sig",
  "effect_allele", "effect_size", "effect_measure", "effect_unit", "trait_efo_id", "flags", "DP", "GQ", "qual"];

/** The main columns of a module's table, none (all are shown) for a table of another shape. */
export function mainColumns(columns: string[]): string[] {
  const own = columns.find((c) => c.startsWith("rsid_"));
  if (!own || !columns.includes("conclusion")) return [];
  return [own, ...MAIN.filter((c) => c !== "rsid" && columns.includes(c))];
}

/** The table each module's run wrote about a person, open in the page (Anton, 2026-12-25: "modules produce annotated
 * parquets but I do not see a tab for it"): choose the person in a cohort, then the module; sort and filter by any column. */
export function AnnotatedTables(props: { people: { sample: SampleInfo; label: string }[]; moduleTitle: (name: string) => string }) {
  const [who, setWho] = createSignal<string | null>(null);
  const person = createMemo(() => props.people.find((p) => p.sample.sample_id === who()) ?? props.people[0]);
  const [outputs] = createResource(() => person()?.sample, listOutputs);
  const title = (f: OutputFile) => `${f.kind === "ensembl" ? "Whole genome" : props.moduleTitle(f.module ?? f.name)}: ${KIND_WORDS[f.kind] ?? f.kind}`;
  const tables = createMemo(() => (outputs.error || outputs.loading ? [] : (outputs() ?? []).filter((f) => f.table_url))
    .toSorted((a, b) => title(a).localeCompare(title(b))));
  // The module stays chosen when the person changes, so two people's tables of one module are a click apart.
  const [name, setName] = createSignal<string | null>(null);
  const file = createMemo(() => tables().find((f) => f.name === name()) ?? tables()[0]);
  return (
    <div class="annotated-tables">
      <Show when={props.people.length > 1}>
        <div class="ui small buttons annotated-people" role="group" aria-label="Whose table">
          <For each={props.people}>
            {(p) => (
              <button type="button" class="ui button" classList={{ teal: person()?.sample.sample_id === p.sample.sample_id }}
                      aria-pressed={person()?.sample.sample_id === p.sample.sample_id} onClick={() => setWho(p.sample.sample_id)}>{p.label}</button>
            )}
          </For>
        </div>
      </Show>
      <Switch>
        <Match when={outputs.error}><div class="ui negative message">The tables could not be listed: {String(outputs.error?.message)}</div></Match>
        <Match when={outputs.loading}><p class="muted"><i class="notched circle loading icon" />Reading the list of tables…</p></Match>
        <Match when={tables().length === 0}><p class="muted">No table yet: an analysis writes one per module.</p></Match>
        <Match when={file()} keyed>
          {(f) => (
            <>
              <div class="annotated-head">
                <label>Table{" "}
                  <select aria-label="Which table" onChange={(e) => setName(e.currentTarget.value)}>
                    <For each={tables()}>{(t) => <option value={t.name} selected={t.name === f.name}>{title(t)}</option>}</For>
                  </select>
                </label>
                <span class="muted">{tables().length} tables of {person()?.label}</span>
                <span class="spacer" />
                <a class="ui mini basic teal button" href={f.url} download={f.name}><i class="download icon" aria-hidden="true" />Download</a>
              </div>
              <FileTable label={title(f)} main={mainColumns} load={(ask) => tablePage(f.table_url ?? "", ask)} />
            </>
          )}
        </Match>
      </Switch>
    </div>
  );
}

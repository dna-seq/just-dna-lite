import { createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { listModules, startAnnotation, type JobView, type ModuleSummary, type SampleInfo } from "../api/client";
import { ModuleFor } from "./SpeciesIcon";

const HUMAN = "homo_sapiens";

/** Whether a module can be matched to a genome: the same species, on the reference genome it is analysed on. A human
 * file is always analysed on GRCh38 (one on GRCh37 is converted), as `builds.module_assembly_refusal` decides it. */
function fits(module: ModuleSummary, genome: SampleInfo): boolean {
  if (module.species === undefined) return true;
  if (module.species !== (genome.species_id ?? HUMAN)) return false;
  const on = module.species === HUMAN ? "GRCh38" : genome.analysed_build;
  return !on || module.assembly === on;
}

/** Choose modules and start an annotation of the given samples (Anton, 2026-12-22: "I could not even select modules
 * for the run. Everything was in old ui"). Every module starts ticked, as the old app's *all modules* does.
 * The list follows the open sample: only modules for its species and reference genome are offered, the others named
 * under it with what they are for (Anton, 2026-12-26). Run posts
 * `POST /api/annotations` and hands the started job to the view, which opens its Analysis runs tab. */
export function ModulePicker(props: {
  genomes: SampleInfo[];
  user: string;
  who: string;
  onStarted: (job: JobView) => void;
  onClose: () => void;
}) {
  const [modules] = createResource(() => listModules());
  const [off, setOff] = createSignal<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  const [ensembl, setEnsembl] = createSignal(false);
  const [scores, setScores] = createSignal("");
  // PGS Catalog ids as typed, separated by spaces or commas; each must be PGS and six digits, as the API checks.
  const scoreIds = () => scores().split(/[\s,;]+/).map((id) => id.trim().toUpperCase()).filter(Boolean);
  const badScores = () => scoreIds().filter((id) => !/^PGS\d{6}$/.test(id));
  const byTitle = () => [...(modules() ?? [])].sort((a, b) => (a.title ?? a.name).localeCompare(b.title ?? b.name));
  const all = () => byTitle().filter((m) => props.genomes.some((g) => fits(m, g)));
  const unfit = () => byTitle().filter((m) => !props.genomes.some((g) => fits(m, g)));
  // Said once above the list where every module is for the same species and reference genome, else on each row.
  const mixed = () => new Set(all().map((m) => `${m.species} ${m.assembly}`)).size > 1;
  const sampleIds = () => props.genomes.map((g) => g.sample_id);
  const chosen = () => all().filter((m) => !off().has(m.name)).map((m) => m.name);
  const toggle = (name: string) => {
    const next = new Set(off());
    if (!next.delete(name)) next.add(name);
    setOff(next);
  };
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      props.onStarted(await startAnnotation(sampleIds(), chosen(), props.user, { ensembl: ensembl(), pgsIds: scoreIds() }));
    } catch (problem) {
      setError(String((problem as Error).message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div class="module-picker" role="group" aria-label="Choose annotation modules">
      <div class="module-picker-head">
        <b>Annotate {props.who}</b>
        <span class="muted">{chosen().length} of {all().length} modules chosen</span>
        <Show when={!mixed() && all()[0]}>{(m) => <ModuleFor species={m().species} assembly={m().assembly} />}</Show>
        <span class="spacer" />
        <button type="button" class="ui mini basic button" onClick={() => setOff(new Set())}>All</button>
        <button type="button" class="ui mini basic button" onClick={() => setOff(new Set(all().map((m) => m.name)))}>None</button>
        <button type="button" class="ui mini basic icon button" aria-label="Close" title="Close" onClick={props.onClose}>
          <i class="close icon" aria-hidden="true" />
        </button>
      </div>
      <Switch>
        <Match when={modules.error}>
          <div class="ui negative message">The modules could not be read: {String(modules.error?.message)}</div>
        </Match>
        <Match when={modules.loading}>
          <p class="muted"><i class="notched circle loading icon" />Reading the modules…</p>
        </Match>
        <Match when={true}>
          <div class="module-picker-list">
            <For each={all()}>
              {(m) => (
                <label class="module-choice" classList={{ chosen: !off().has(m.name) }} title={m.name}>
                  <input type="checkbox" checked={!off().has(m.name)} onChange={() => toggle(m.name)} />
                  <span><i class={`${m.icon ?? "dna"} icon`} style={{ color: m.color ?? undefined }} aria-hidden="true" />{m.title ?? m.name}</span>
                  <Show when={m.version}><small class="muted">{m.version}</small></Show>
                  <Show when={mixed()}><ModuleFor species={m.species} assembly={m.assembly} /></Show>
                </label>
              )}
            </For>
          </div>
          <Show when={unfit().length > 0}>
            <details class="module-unfit">
              <summary>{unfit().length} more {unfit().length === 1 ? "module is" : "modules are"} for another species or reference genome</summary>
              <p class="muted">Their positions do not match {props.genomes.length === 1 ? "this genome" : "these genomes"}, so they are left out of the run.</p>
              <ul><For each={unfit()}>{(m) => <li>{m.title ?? m.name} <ModuleFor species={m.species} assembly={m.assembly} /></li>}</For></ul>
            </details>
          </Show>
        </Match>
      </Switch>
      <div class="module-picker-options">
        <label class="module-option" title="Adds Ensembl's consequence, clinical, predictor and frequency columns for every variant of the file. Slow, and it needs the Ensembl data on this machine.">
          <input type="checkbox" checked={ensembl()} onChange={(event) => setEnsembl(event.currentTarget.checked)} />
          <span>Also annotate every variant with Ensembl <small class="muted">(slow; needs the Ensembl data)</small></span>
        </label>
        <label class="module-option">
          <span>Polygenic scores for the report <small class="muted">(PGS Catalog ids, optional)</small></span>
          <input type="text" placeholder="PGS000018 PGS000004" value={scores()} aria-invalid={badScores().length > 0}
                 onInput={(event) => setScores(event.currentTarget.value)} />
        </label>
        <Show when={badScores().length > 0}>
          <small class="module-option-problem">Not a PGS Catalog id: {badScores().join(", ")}. An id is PGS and six digits.</small>
        </Show>
      </div>
      <Show when={error()}>
        <div class="ui negative message">The annotation did not start: {error()}</div>
      </Show>
      <div class="module-picker-foot">
        <button type="button" class="ui teal button" classList={{ loading: busy() }}
                disabled={busy() || chosen().length === 0 || props.genomes.length === 0 || badScores().length > 0} onClick={() => void run()}>
          <i class="play icon" aria-hidden="true" />
          Run {chosen().length} {chosen().length === 1 ? "module" : "modules"} on {props.who}
        </button>
        <span class="muted">A whole genome takes a few minutes. The run shows on the Analysis runs tab, and its report on Reports.</span>
      </div>
    </div>
  );
}

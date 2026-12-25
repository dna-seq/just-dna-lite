import { createResource, createSignal, For, Match, onMount, Show, Switch } from "solid-js";
import { listModules, startAnnotation, type JobView } from "../api/client";

/** Choose modules and start an annotation of the given samples (Anton, 2026-12-22: "I could not even select modules
 * for the run. Everything was in old ui"). Every module starts ticked, as the old app's *all modules* does; Run posts
 * `POST /api/annotations` and hands the started job to the view, which opens its Analysis runs tab. A cohort's picker
 * also has a tick per person, so one of them, or some, can be annotated long before anybody is compared (Anton,
 * 2026-12-26: "I should be able to add annotations before I decide on running the cohort"). */
export function ModulePicker(props: {
  people: { id: string; label: string }[];
  /** Who is ticked at first; everyone when left out. */
  chosenAtFirst?: string[];
  user: string;
  onStarted: (job: JobView) => void;
  onClose: () => void;
}) {
  const [modules] = createResource(() => listModules());
  const [off, setOff] = createSignal<ReadonlySet<string>>(new Set());
  const [skipped, setSkipped] = createSignal<ReadonlySet<string>>(
    new Set(props.chosenAtFirst ? props.people.map((p) => p.id).filter((id) => !props.chosenAtFirst?.includes(id)) : []));
  const picked = () => props.people.filter((p) => !skipped().has(p.id));
  const who = () => (picked().length === 1 ? picked()[0].label : `${picked().length} samples`);
  const toggled = (set: ReadonlySet<string>, name: string) => {
    const next = new Set(set);
    if (!next.delete(name)) next.add(name);
    return next;
  };
  let box: HTMLDivElement | undefined;
  onMount(() => box?.scrollIntoView({ behavior: "smooth", block: "nearest" }));
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  const [ensembl, setEnsembl] = createSignal(false);
  const [scores, setScores] = createSignal("");
  // PGS Catalog ids as typed, separated by spaces or commas; each must be PGS and six digits, as the API checks.
  const scoreIds = () => scores().split(/[\s,;]+/).map((id) => id.trim().toUpperCase()).filter(Boolean);
  const badScores = () => scoreIds().filter((id) => !/^PGS\d{6}$/.test(id));
  const all = () => [...(modules() ?? [])].sort((a, b) => (a.title ?? a.name).localeCompare(b.title ?? b.name));
  const chosen = () => all().filter((m) => !off().has(m.name)).map((m) => m.name);
  const toggle = (name: string) => setOff(toggled(off(), name));
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      props.onStarted(await startAnnotation(picked().map((p) => p.id), chosen(), props.user, { ensembl: ensembl(), pgsIds: scoreIds() }));
    } catch (problem) {
      setError(String((problem as Error).message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div class="module-picker" role="group" aria-label="Choose annotation modules" ref={box}>
      <div class="module-picker-head">
        <b>Annotate {who()}</b>
        <span class="muted">{chosen().length} of {all().length} modules chosen</span>
        <span class="spacer" />
        <button type="button" class="ui mini basic button" onClick={() => setOff(new Set())}>All</button>
        <button type="button" class="ui mini basic button" onClick={() => setOff(new Set(all().map((m) => m.name)))}>None</button>
        <button type="button" class="ui mini basic icon button" aria-label="Close" title="Close" onClick={props.onClose}>
          <i class="close icon" aria-hidden="true" />
        </button>
      </div>
      <Show when={props.people.length > 1}>
        <div class="module-picker-people" role="group" aria-label="Whom to annotate">
          <span class="muted">On whom</span>
          <For each={props.people}>
            {(person) => (
              <label class="module-choice" classList={{ chosen: !skipped().has(person.id) }} title={person.id}>
                <input type="checkbox" checked={!skipped().has(person.id)} onChange={() => setSkipped(toggled(skipped(), person.id))} />
                <span>{person.label}</span>
              </label>
            )}
          </For>
        </div>
      </Show>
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
                </label>
              )}
            </For>
          </div>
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
                disabled={busy() || chosen().length === 0 || picked().length === 0 || badScores().length > 0} onClick={() => void run()}>
          <i class="play icon" aria-hidden="true" />
          Run {chosen().length} {chosen().length === 1 ? "module" : "modules"} on {who()}
        </button>
        <span class="muted">A whole genome takes a few minutes. The run shows on the Analysis runs tab, and its report on Reports.</span>
      </div>
    </div>
  );
}

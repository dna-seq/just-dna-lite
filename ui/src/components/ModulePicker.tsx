import { createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { listModules, startAnnotation, type JobView } from "../api/client";

/** Choose modules and start an annotation of the given samples (Anton, 2026-12-22: "I could not even select modules
 * for the run. Everything was in old ui"). Every module starts ticked, as the old app's *all modules* does; Run posts
 * `POST /api/annotations` and hands the started job to the view, which opens its Analysis runs tab. */
export function ModulePicker(props: {
  sampleIds: string[];
  user: string;
  who: string;
  onStarted: (job: JobView) => void;
  onClose: () => void;
}) {
  const [modules] = createResource(listModules);
  const [off, setOff] = createSignal<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  const all = () => [...(modules() ?? [])].sort((a, b) => (a.title ?? a.name).localeCompare(b.title ?? b.name));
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
      props.onStarted(await startAnnotation(props.sampleIds, chosen(), props.user));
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
                  <span>{m.title ?? m.name}</span>
                  <Show when={m.version}><small class="muted">{m.version}</small></Show>
                </label>
              )}
            </For>
          </div>
        </Match>
      </Switch>
      <Show when={error()}>
        <div class="ui negative message">The annotation did not start: {error()}</div>
      </Show>
      <div class="module-picker-foot">
        <button type="button" class="ui teal button" classList={{ loading: busy() }}
                disabled={busy() || chosen().length === 0 || props.sampleIds.length === 0} onClick={() => void run()}>
          <i class="play icon" aria-hidden="true" />
          Run {chosen().length} {chosen().length === 1 ? "module" : "modules"} on {props.who}
        </button>
        <span class="muted">A whole genome takes a few minutes. The run shows on the Analysis runs tab, and its report on Reports.</span>
      </div>
    </div>
  );
}

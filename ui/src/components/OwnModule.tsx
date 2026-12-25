import { createSignal, For, onCleanup, Show } from "solid-js";
import { ApiError, dagsterRunUrl, followJob, ModuleRefused, uploadModule, type JobView, type SpecFindings } from "../api/client";

const size = (bytes: number): string => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

/** What the check said, errors open and warnings folded: a warning does not stop the module. */
function Findings(props: { findings: SpecFindings }) {
  return (
    <>
      <Show when={props.findings.errors.length > 0}>
        <ul class="own-module-findings"><For each={props.findings.errors}>{(text) => <li>{text}</li>}</For></ul>
      </Show>
      <Show when={props.findings.warnings.length > 0}>
        <details class="own-module-warnings">
          <summary>{props.findings.warnings.length === 1 ? "1 warning" : `${props.findings.warnings.length} warnings`} from the check</summary>
          <ul class="own-module-findings"><For each={props.findings.warnings}>{(text) => <li>{text}</li>}</For></ul>
        </details>
      </Show>
    </>
  );
}

/** Add your own module (the old Module Creator's *Add*; `POST /api/modules/uploads`): a zip of a module's source
 * files, checked at once and then built in a job, or of a module already built, installed at once. A name already on
 * this machine is asked about before anything is written over. */
export function OwnModule(props: { onAdded: () => void; onClose: () => void }) {
  const [file, setFile] = createSignal<File | null>(null);
  const [sending, setSending] = createSignal(false);
  const [job, setJob] = createSignal<JobView | null>(null);
  const [taken, setTaken] = createSignal<string | null>(null);
  const [findings, setFindings] = createSignal<SpecFindings | null>(null);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  // The build's run in Dagster, linked while it goes on and after it ended: its log says what the compiler said.
  const [runUrl, setRunUrl] = createSignal<string | null>(null);
  let stop: (() => void) | undefined;
  onCleanup(() => stop?.());
  const busy = () => sending() || job() !== null;
  const reset = () => { setTaken(null); setFindings(null); setNote(null); setRunUrl(null); };
  const send = async (replace: boolean) => {
    const chosen = file();
    if (!chosen || busy()) return;
    reset();
    setSending(true);
    try {
      const answer = await uploadModule(chosen, replace);
      setFindings(answer.validation);
      if (answer.job) {
        const name = answer.module_name;
        setJob(answer.job);
        const seen = (view: JobView) => { setJob(view); setRunUrl(view.run_id ? dagsterRunUrl(view, view.run_id) : null); };
        stop = followJob(answer.job.job_id, seen, (end) => {
          setJob(null);
          if (end?.status === "succeeded") {
            setNote({ kind: "positive", text: `${name} is built and ready to use in New analysis.` });
            setFile(null);
            props.onAdded();
          } else {
            setNote({ kind: "negative", text: `${name} was not built: ${end?.error ?? end?.status ?? "the job's end is not known"}` });
          }
        });
      } else {
        const warnings = answer.install?.warnings ?? [];
        setNote({ kind: "positive", text: `${answer.module_name} is installed.${warnings.length > 0 ? ` ${warnings.join(" ")}` : ""}` });
        setFile(null);
        props.onAdded();
      }
    } catch (problem) {
      if (problem instanceof ModuleRefused) {
        setFindings(problem.findings);
        setNote({ kind: "negative", text: "The module did not pass the check, so nothing was added. What to correct:" });
      } else if (problem instanceof ApiError && problem.status === 409) setTaken(problem.message);
      else setNote({ kind: "negative", text: problem instanceof Error ? problem.message : String(problem) });
    } finally {
      setSending(false);
    }
  };
  return (
    <section class="own-module" aria-label="Add your own module">
      <div class="own-module-head">
        <h3><i class="cubes icon" aria-hidden="true" />Add your own module</h3>
        <button type="button" class="ui mini basic button" onClick={() => props.onClose()}>Close</button>
      </div>
      <p>
        Choose a zip of the module's folder. It may hold the source files (<code>module_spec.yaml</code> and its tables,
        such as <code>variants.csv</code>), which are checked and then built here, or a module that is already built. The
        file stays on this machine: nothing is published.
      </p>
      <div class="own-module-row">
        <label class="ui basic teal button" classList={{ disabled: busy() }}>
          <i class="file archive outline icon" aria-hidden="true" />{file() ? "Choose another zip" : "Choose a zip"}
          <input type="file" accept=".zip,application/zip" class="own-module-file" disabled={busy()}
                 onChange={(event) => {
                   const chosen = event.currentTarget.files?.[0];
                   event.currentTarget.value = "";
                   if (chosen) { reset(); setFile(chosen); }
                 }} />
        </label>
        <Show when={file()}>{(f) => <span class="own-module-name">{f().name} <small class="muted">{size(f().size)}</small></span>}</Show>
        <button type="button" class="ui teal button" classList={{ loading: sending() }} disabled={file() === null || busy() || taken() !== null}
                onClick={() => void send(false)}>
          <i class="upload icon" aria-hidden="true" />Check and add
        </button>
      </div>
      <Show when={job()}>
        <p role="status"><i class="notched circle loading icon" aria-hidden="true" />The check passed. Building the module; the first build on a machine can take several minutes.</p>
      </Show>
      <Show when={taken()}>
        {(text) => (
          <div class="ui warning message own-module-taken" role="alert">
            <span>{text()}. Replacing it cannot be undone.</span>
            <button type="button" class="ui mini orange button" onClick={() => void send(true)}>Replace it</button>
            <button type="button" class="ui mini basic button" onClick={() => { reset(); setFile(null); }}>Keep the old one</button>
          </div>
        )}
      </Show>
      <Show when={note()}>{(n) => <div class={`ui ${n().kind} message`} role="status">{n().text}</div>}</Show>
      <Show when={runUrl()}>
        {(url) => (
          <p>
            <a class="ui small basic blue button" href={url()} target="_blank" rel="noopener">
              <i class="external alternate icon" aria-hidden="true" />Module build in Dagster
            </a>
          </p>
        )}
      </Show>
      <Show when={findings()}>{(f) => <Findings findings={f()} />}</Show>
    </section>
  );
}

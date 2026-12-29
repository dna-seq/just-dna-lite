import { createResource, createSignal, Show } from "solid-js";
import { installStoreModule, listMissingDefaults } from "../api/client";
import { Notice } from "./Fomantic";

/** Says which of the app's standard modules are not installed, and installs them (issue 66): a first start while the
 * store was out of reach installed 12 of 19, and a report made without the others looks complete. */
export function MissingModules(props: { onInstalled?: () => void; changes?: number }) {
  const [missing, { refetch }] = createResource(() => props.changes ?? 0, listMissingDefaults);
  const [step, setStep] = createSignal<string | null>(null);
  const [problem, setProblem] = createSignal<string | null>(null);
  const list = () => (missing.error ? [] : (missing.latest ?? []));
  const install = async () => {
    const wanted = [...list()];
    const failed: string[] = [];
    let reason = "";
    setProblem(null);
    for (const [i, m] of wanted.entries()) {
      setStep(`Installing ${m.title} (${i + 1} of ${wanted.length})`);
      try {
        await installStoreModule(m, null, m.version ?? undefined);
      } catch (error) {
        failed.push(m.title);
        reason = String((error as Error).message);
      }
    }
    await refetch();
    setStep(null);
    if (failed.length > 0) setProblem(`Not installed: ${failed.join(", ")}. ${reason}`);
    if (failed.length < wanted.length) props.onInstalled?.();
  };
  return (
    <Show when={list().length > 0}>
      <div class="missing-modules" role="status">
        <Notice icon="puzzle piece" kind="warning">
          <p>
            <b>{list().length === 1 ? "One of the app's standard modules is" : `${list().length} of the app's standard modules are`} not installed.</b>
            {" "}A report made now leaves {list().length === 1 ? "it" : "them"} out.
          </p>
          <Show when={problem()}><p>{problem()}</p></Show>
          <button type="button" class="ui small teal button" classList={{ loading: step() !== null }} disabled={step() !== null} onClick={() => void install()}>
            <i class="download icon" aria-hidden="true" />Install {list().length === 1 ? "it" : "them"} now
          </button>
          <Show when={step()}><span class="muted"> {step()}</span></Show>
          <details class="missing-names">
            <summary>{list().length === 1 ? "Which one" : "Which ones"}</summary>
            <p>{list().map((m) => m.title).join(", ")}. The app could not install {list().length === 1 ? "it" : "them"} when it started.</p>
          </details>
        </Notice>
      </div>
    </Show>
  );
}

import { createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { listPredictionModels, startPrediction, type JobView, type SampleInfo } from "../api/client";

/** Run a prediction model on one sample: the old app's *Run a prediction* panel on the API's routes. Model cards
 * from `GET /api/predictions/models`, the variant set (what the latest analysis matched, or every variant in a
 * region), the cap, Run. The API makes every check (build, prepared file, region, a run already going) and its
 * reason is shown as it words it; the started job goes to the view, which opens its Analysis runs tab. */
export function PredictionPanel(props: {
  sample: SampleInfo;
  who: string;
  onStarted: (job: JobView) => void;
  onClose: () => void;
}) {
  const [models] = createResource(listPredictionModels);
  const [picked, setPicked] = createSignal<string | null>(null);
  const [variantSet, setVariantSet] = createSignal<"annotated" | "region">("annotated");
  const [region, setRegion] = createSignal("");
  const [cap, setCap] = createSignal<number | null>(null);
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  const modelId = () => picked() ?? models()?.default_model ?? "";
  const limit = () => models()?.max_variants_limit ?? 1;
  const maxVariants = () => cap() ?? models()?.default_max_variants ?? 1;
  const capProblem = () => !Number.isInteger(maxVariants()) || maxVariants() < 1 || maxVariants() > limit();
  const regionMissing = () => variantSet() === "region" && region().trim() === "";
  // The chosen model's own measured time for each variant scored (the API's `seconds_per_variant`).
  const perVariant = () => models()?.models.find((model) => model.id === modelId())?.seconds_per_variant ?? 90;
  const minutes = () => Math.max(1, Math.round((maxVariants() * perVariant()) / 60));
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      props.onStarted(await startPrediction(props.sample, {
        model_id: modelId(), variant_set: variantSet(), max_variants: maxVariants(),
        ...(variantSet() === "region" ? { region: region().trim() } : {}),
      }));
    } catch (problem) {
      setError(String((problem as Error).message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div class="module-picker prediction-panel" role="group" aria-label="Run a prediction">
      <div class="module-picker-head">
        <b>Run a prediction on {props.who}</b>
        <span class="spacer" />
        <button type="button" class="ui mini basic icon button" aria-label="Close" title="Close" onClick={props.onClose}>
          <i class="close icon" aria-hidden="true" />
        </button>
      </div>
      <Switch>
        <Match when={models.error}>
          <div class="ui negative message">The prediction models could not be read: {String(models.error?.message)}</div>
        </Match>
        <Match when={models.loading}>
          <p class="muted"><i class="notched circle loading icon" />Reading the models…</p>
        </Match>
        <Match when={models()}>
          <div class="prediction-models" role="radiogroup" aria-label="Model">
            <For each={models()!.models}>
              {(model) => (
                <label class="prediction-model" classList={{ chosen: modelId() === model.id }}>
                  <input type="radio" name="prediction-model" checked={modelId() === model.id}
                         onChange={() => setPicked(model.id)} />
                  <span class="prediction-model-text">
                    <b>{model.title}{model.superseded ? " (superseded)" : ""}</b>
                    <span>{model.summary}</span>
                    <small class="muted">
                      By {model.author} · licence <a href={model.licence_url} target="_blank" rel="noopener">{model.licence}</a>
                      {" · "}<a href={model.card_url} target="_blank" rel="noopener">model page</a>
                      <Show when={model.collection_url}>
                        {" · "}<a href={model.collection_url!} target="_blank" rel="noopener">collection</a>
                      </Show>
                      {" · "}reads {model.window.toLocaleString("en")} bases around each variant
                    </small>
                    <small class="muted">
                      <i class={model.cached ? "green check circle icon" : "orange cloud download icon"} aria-hidden="true" />
                      {model.cached ? "The model is on this machine." : "The first run downloads the model, which takes longer."}
                    </small>
                    <small class="prediction-note">{model.research_note}</small>
                  </span>
                </label>
              )}
            </For>
          </div>
          <div class="module-picker-options prediction-options">
            <label class="module-option">
              <input type="radio" name="prediction-set" checked={variantSet() === "annotated"}
                     onChange={() => setVariantSet("annotated")} />
              <span>The variants the latest analysis matched</span>
            </label>
            <label class="module-option">
              <input type="radio" name="prediction-set" checked={variantSet() === "region"}
                     onChange={() => setVariantSet("region")} />
              <span>Every variant in a region</span>
            </label>
            <Show when={variantSet() === "region"}>
              <label class="module-option">
                <span>Region <small class="muted">(at most {models()!.max_region_bp.toLocaleString("en")} bases)</small></span>
                <input type="text" placeholder="7:117,559,000-117,560,000" value={region()} aria-label="Region"
                       onInput={(event) => setRegion(event.currentTarget.value)} />
              </label>
            </Show>
            <label class="module-option">
              <span>Score at most</span>
              <input type="number" class="prediction-cap" min="1" max={limit()} step="1" value={maxVariants()}
                     aria-label="Most variants to score" aria-invalid={capProblem()}
                     onInput={(event) => setCap(event.currentTarget.valueAsNumber)} />
              <span>variants <small class="muted">(1 to {limit()})</small></span>
            </label>
          </div>
          <Show when={capProblem()}>
            <small class="module-option-problem">Give a whole number of variants from 1 to {limit()}.</small>
          </Show>
        </Match>
      </Switch>
      <Show when={error()}>
        <div class="ui negative message">The prediction did not start: {error()}</div>
      </Show>
      <div class="module-picker-foot">
        <button type="button" class="ui teal button" classList={{ loading: busy() }}
                disabled={busy() || !models() || modelId() === "" || capProblem() || regionMissing()} onClick={() => void run()}>
          <i class="play icon" aria-hidden="true" />
          Run the prediction
        </button>
        <span class="muted">
          About {perVariant()} seconds for each variant, so about {minutes()} {minutes() === 1 ? "minute" : "minutes"}.
          The run shows on the Analysis runs tab, and its report on Reports under Prediction reports.
        </span>
      </div>
    </div>
  );
}

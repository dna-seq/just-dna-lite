import { Show } from "solid-js";
import { JOURNEY_SVG, STEPS_SVG } from "./journey";

/** What the main area shows when nothing is open: the old app's start page (Anton, 2026-12-22: "in the old version by
 * default (if nothing is selected) we had an infographics explaining where you are, but now I just see empty"): where a
 * VCF comes from, then the steps inside the app. The two pills of step 1 open the Sample editor (to upload) and the
 * example cohort of public genomes. */
export function StartView(props: { onUpload: () => void; onExample: (() => void) | null; apiError?: string }) {
  const go = (event: Event) => {
    const target = (event.target as Element | null)?.closest("[data-go]");
    if (!target) return;
    if (event instanceof KeyboardEvent && event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    if (target.getAttribute("data-go") === "editor") props.onUpload();
    else props.onExample?.();
  };
  return (
    <section class="view start-view">
      <div class="banner">
        <i class="arrow left icon" aria-hidden="true" />
        <span>Start in the left panel: open a cohort, start a new one, or open the Sample editor.</span>
      </div>
      <Show when={props.apiError}>
        <div class="ui negative message">
          The API did not answer: {props.apiError}. Start it with <code>uv run pipelines api</code>.
        </div>
      </Show>
      <div class="start-body">
        <h1 class="start-title"><i class="dna icon" aria-hidden="true" />Just-DNA-Lite</h1>
        <p class="start-lead">Explore your genome on your own computer. Nothing is sent to a server.</p>
        <div class="ui negative message start-disclaimer">
          <div class="header">Medical disclaimer (research use only)</div>
          <p>
            This tool is for research, educational, and self-exploration purposes only. It is <b>not a medical device</b> and
            provides no medical advice. The genetic modules and polygenic risk scores here are <b>not clinically
            validated</b>. Do not use this tool for diagnostic or medical decisions. Interesting findings should be
            re-tested with a clinically validated method in a certified lab.
          </p>
        </div>
        <p class="start-text">
          You need a VCF: the file your sequencing provider already produced. It is a table of places your DNA differs
          from a reference genome. The diagram below shows how that file is made, and what you do with it here.
        </p>
        <div class="start-diagram" innerHTML={JOURNEY_SVG} />
        <div class="start-steps" onClick={go} onKeyDown={go}>
          <div class="start-steps-title"><i class="search plus icon" aria-hidden="true" />Inside Just-DNA-Lite: your steps</div>
          <p class="start-steps-note">The green buttons open the matching place in the left panel; grey boxes are a map of what happens where.</p>
          <div innerHTML={STEPS_SVG} />
        </div>
      </div>
    </section>
  );
}

import { createEffect, createResource, createSignal, For, Match, onCleanup, Show, Switch } from "solid-js";
import type { CohortPrs, CohortPrsScore, PrsModels, PrsPersonSummary, PrsReading, VegaLiteSpec } from "../api/client";
import { ExplainScore } from "./ExplainScore";
import { Notice } from "./Fomantic";
import { reportLook } from "./prsChartLook";

/** The three scripts just-prs's own HTML reports load (`just_prs.viz`, vega 6, vega-lite 6, vega-embed 7): drawn
 * from the CDN as the old app's PRS tab does, so the UI adds no npm dependency for one chart. */
const VEGA_SCRIPTS = [
  "https://cdn.jsdelivr.net/npm/vega@6",
  "https://cdn.jsdelivr.net/npm/vega-lite@6",
  "https://cdn.jsdelivr.net/npm/vega-embed@7",
];

type VegaEmbed = (el: HTMLElement, spec: VegaLiteSpec, options: Record<string, unknown>) => Promise<{ finalize: () => void }>;

let vegaLoading: Promise<VegaEmbed> | null = null;

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`${src} could not be loaded (is this computer offline?)`));
    document.head.appendChild(script);
  });
}

/** Vega's three scripts, loaded once per page, in order (each needs the one before). */
function loadVega(): Promise<VegaEmbed> {
  const ready = (window as unknown as { vegaEmbed?: VegaEmbed }).vegaEmbed;
  if (ready) return Promise.resolve(ready);
  vegaLoading ??= VEGA_SCRIPTS.reduce((chain, src) => chain.then(() => loadScript(src)), Promise.resolve())
    .then(() => (window as unknown as { vegaEmbed: VegaEmbed }).vegaEmbed)
    .catch((failure: unknown) => {
      vegaLoading = null;
      throw failure;
    });
  return vegaLoading;
}

/** One Vega-Lite spec, drawn at its container's width (the API sets `width: "container"`). */
export function VegaChart(props: { spec: VegaLiteSpec }) {
  let el!: HTMLDivElement;
  const [error, setError] = createSignal<string | null>(null);
  let view: { finalize: () => void } | null = null;
  createEffect(() => {
    const spec = reportLook(props.spec, window.matchMedia("(max-width: 600px)").matches);
    setError(null);
    loadVega()
      .then((embed) => embed(el, spec, { actions: { export: true, source: false, compiled: false, editor: false }, renderer: "svg" }))
      .then((result) => {
        view?.finalize();
        view = result;
      })
      .catch((failure: unknown) => setError(String((failure as Error).message ?? failure)));
  });
  onCleanup(() => view?.finalize());
  return (
    <>
      <Show when={error()}>
        <Notice icon="exclamation circle" kind="negative"><p>The chart could not be drawn: {error()}</p></Notice>
      </Show>
      <div class="prs-chart" ref={el} />
    </>
  );
}

/** The middle of a list of numbers; null for none. */
export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** What a trait row says of one person: the middle of their percentiles over the trait's scores, and how many scores
 * gave one. Computed here from the cells (the lead, 653742085), never sent by the API. Models of one trait may point
 * opposite ways, so it is the middle of the percentiles on the trait's own axis (`axis_percentile`), never of the
 * models' own numbers. */
export function personSummary(scores: CohortPrsScore[], member: string): { typical: number | null; withPercentile: number; scored: number } {
  const cells = scores.map((s) => s.results[member]).filter((c) => c !== null && c !== undefined && c.source !== "not_for_species");
  const percentiles = cells.map((c) => c!.axis_percentile).filter((p): p is number => p !== null);
  return { typical: median(percentiles), withPercentile: percentiles.length, scored: cells.length };
}

/** The Polygenic scores tab's By trait view (Anton, 653739774: "proper distribution charts like it did with just prs
 * ui and vega, with by trait distribution by default"): one row per trait, each person's typical percentile beside it,
 * the open row showing just-prs's distribution chart of its scores with every person as a series. The first trait is
 * open at first. */
export function PrsByTrait(props: {
  prs: CohortPrs;
  query: string;
  label: (id: string) => string;
  ordinal: (n: number) => string;
  chart: (pgsIds: string[]) => Promise<VegaLiteSpec>;
  /** Each person's summary of a trait's scores (the old report's cards); absent where the server cannot give it. */
  summary?: (pgsIds: string[]) => Promise<{ people: PrsPersonSummary[] }>;
  /** Which models the summary counts: a change reads the open trait's summary again. */
  models?: PrsModels;
  /** How the scores shown were read, for the question about one of them. */
  reading?: PrsReading;
}) {
  const byId = () => new Map(props.prs.scores.map((s) => [s.pgs_id, s]));
  const traits = () => {
    const q = props.query.trim().toLowerCase();
    return props.prs.traits.filter((t) => !q || t.label.toLowerCase().includes(q) || t.pgs_ids.some((id) => {
      const s = byId().get(id);
      return id.toLowerCase().includes(q) || (s?.trait ?? "").toLowerCase().includes(q);
    }));
  };
  const [open, setOpen] = createSignal<string | null>(props.prs.traits[0]?.label ?? null);
  return (
    <div class="prs-traits" role="list">
      <For each={traits()}>
        {(trait) => {
          const scores = () => trait.pgs_ids.map((id) => byId().get(id)).filter((s): s is CohortPrsScore => s !== undefined);
          const isOpen = () => open() === trait.label;
          /** Nobody has one of these scores as they are being read now: nothing to sum up or draw, which is not the
           * same as a score without a reference population. */
          const nothingScored = () => props.prs.members.every((m) => personSummary(scores(), m).scored === 0);
          return (
            <div class="prs-trait" classList={{ open: isOpen() }} role="listitem">
              <button type="button" class="prs-trait-head" aria-expanded={isOpen()} onClick={() => setOpen(isOpen() ? null : trait.label)}>
                <i class={`${isOpen() ? "caret down" : "caret right"} icon`} aria-hidden="true" />
                <span class="prs-trait-name">
                  <b>{trait.label}</b>
                  <small class="muted">{trait.pgs_ids.length === 1 ? "1 score" : `${trait.pgs_ids.length} scores`}
                    <Show when={trait.axis}> · higher = {trait.axis}</Show></small>
                </span>
                <For each={props.prs.members}>
                  {(member) => {
                    const sum = () => personSummary(scores(), member);
                    return (
                      <span class="prs-trait-person" title={`${props.label(member)}: the middle of ${sum().withPercentile} percentile(s) over this trait's scores`}>
                        <small class="muted">{props.label(member)}</small>
                        <Show when={sum().typical !== null} fallback={
                          <small class="muted">{props.prs.not_for_species?.[member] ? "no scores for this species" : sum().scored ? "no percentile yet" : "not scored"}</small>}>
                          <span class="prs-bar"><span class="prs-bar-fill" style={{ width: `${Math.max(2, Math.min(100, sum().typical ?? 0))}%` }} /></span>
                          <b>{props.ordinal(sum().typical ?? 0)}</b>
                        </Show>
                      </span>
                    );
                  }}
                </For>
              </button>
              <Show when={isOpen()}>
                <Show when={!nothingScored()} fallback={
                  <Notice icon="info circle" kind="info"><p>{trait.pgs_ids.length === 1 ? "This score has" : "These scores have"} not been
                    computed{props.reading?.against || props.reading?.asRead ? " in the way chosen above" : ""} yet, so there is nothing to show here.</p></Notice>}>
                  <Show when={props.summary}>
                    {(summary) => <TraitSummary pgsIds={trait.pgs_ids} models={props.models} summary={summary()} label={props.label} ordinal={props.ordinal} />}
                  </Show>
                  <TraitChart pgsIds={trait.pgs_ids} chart={props.chart} />
                  <ExplainScore scores={scores()} members={props.prs.members} label={props.label} reading={props.reading} />
                </Show>
              </Show>
            </div>
          );
        }}
      </For>
      <Show when={traits().length === 0}>
        <p class="muted">No trait matches the filter.</p>
      </Show>
    </div>
  );
}

/** "13%", or "10% to 14%" where the sources differ. */
const share = (low: number, high: number): string => {
  const [a, b] = [low, high].map((v) => (v > 0 && v < 0.01 ? "under 1%" : `${Math.round(v * 100)}%`));
  return a === b ? a : `${a} to ${b}`;
};

/** The old PRS report's cards for one trait, a row per person: median percentile over the models that count, the
 * most reliable model, how many models, how far they spread, and the absolute risk or why there is none. */
function TraitSummary(props: {
  pgsIds: string[];
  models?: PrsModels;
  summary: (pgsIds: string[]) => Promise<{ people: PrsPersonSummary[] }>;
  label: (id: string) => string;
  ordinal: (n: number) => string;
}) {
  const [data] = createResource(() => `${props.pgsIds.join(",")}|${props.models}`, () => props.summary(props.pgsIds));
  const people = () => (data.error ? [] : (data.latest?.people ?? []));
  const pct = (value: number | null) => (value === null ? "none" : props.ordinal(Math.trunc(value)));
  return (
    <Show when={people().length > 0}>
      <div class="trait-summary">
        <For each={people()}>
          {(person) => (
            <div class="trait-summary-row">
              <div class="trait-summary-who">
                <b>{props.label(person.member)}</b>
                <Show when={person.ancestry}><small class="muted">compared with {person.ancestry}</small></Show>
              </div>
              <div class="summary-card">
                <small>Median percentile</small>
                <b>{pct(person.median_percentile)}</b>
                <span class="muted">over {person.n_counted} of {person.n_models} {person.n_models === 1 ? "model" : "models"}</span>
                <Show when={person.axis}><span class="muted">higher = {person.axis}</span></Show>
                <Show when={person.turned.length > 0}>
                  <span class="muted" title={person.turned.join(", ")}>{person.turned.length} turned round: {person.turned.length === 1 ? "it points" : "they point"} the other way</span>
                </Show>
                <Show when={person.not_counted.length > 0}>
                  <span class="muted" title={person.not_counted.map((m) => `${m.pgs_id}: ${m.reason}`).join("\n")}>{person.not_counted.length} left out: direction not reviewed or not known</span>
                </Show>
              </div>
              <div class="summary-card">
                <small>Most reliable model</small>
                <b>{person.most_reliable ?? "none"}</b>
                <span class="muted">{person.most_reliable_percentile === null ? "no percentile for it" : `${pct(person.most_reliable_percentile)} percentile`}</span>
              </div>
              <div class="summary-card">
                <small>Models agree?</small>
                <b>{person.consistency ?? "not said"}</b>
                <span class="muted">{person.spread === null ? "spread not computed" : `spread ${person.spread.toFixed(1)} percentile points`}</span>
              </div>
              <div class="summary-card" title={person.heritability ? `${person.heritability.trait}: ${person.heritability.sources.join("; ")}` : undefined}>
                <small>How heritable</small>
                <Show when={person.heritability} fallback={<><b>not known</b><span class="muted">no estimate for this reference group</span></>}>
                  {(h) => <><b>{share(h().low, h().high)}</b>
                    <span class="muted">of the differences between {h().group} people comes from common DNA variants{h().uncertain ? " (uncertain estimate)" : ""}</span></>}
                </Show>
              </div>
              <div class="summary-card">
                <small>Overall</small>
                <b>{person.signal ?? "not said"}</b>
                <Show when={person.absolute_risk_basis} fallback={
                  <span class="muted">{person.absolute_risk && !person.absolute_risk.startsWith("N/A") ? `absolute risk: ${person.absolute_risk}` : ""}</span>}>
                  <span class="muted">absolute risk{/\d/.test(person.absolute_risk ?? "") ? `: ${person.absolute_risk!.replace("pop. avg:", "average person:")}, ` : " "}{person.absolute_risk_basis}</span>
                </Show>
              </div>
            </div>
          )}
        </For>
      </div>
    </Show>
  );
}

export function TraitChart(props: { pgsIds: string[]; chart: (pgsIds: string[]) => Promise<VegaLiteSpec> }) {
  const [spec] = createResource(() => props.pgsIds.join(","), () => props.chart(props.pgsIds));
  return (
    <div class="prs-trait-body">
      <Switch>
        <Match when={spec.error}>
          <Notice icon="info circle" kind="info">
            <p title={String(spec.error?.message)}>No distribution chart for this trait yet: just-prs has no population
              reference to draw for {props.pgsIds.length === 1 ? `its score (${props.pgsIds[0]})` : `its ${props.pgsIds.length} scores`}, so
              no percentile can be placed on a curve. The By score view lists each one.</p>
          </Notice>
        </Match>
        <Match when={spec.loading}>
          <Notice icon="notched circle loading" kind="info"><p>Drawing the distribution…</p></Notice>
        </Match>
        <Match when={spec()}>{(s) => <VegaChart spec={s()} />}</Match>
      </Switch>
    </div>
  );
}

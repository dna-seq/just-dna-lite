import { createResource, createSignal, For, type JSX, Match, onCleanup, onMount, Show, Switch } from "solid-js";
import { AncestryMap, placesOf } from "./AncestryMap";
import {
  finishedJob,
  followJob,
  getAncestry,
  listAncestryModels,
  startAncestry,
  type AncestryAnswer,
  type AncestryModel,
  type JobView,
  type MixtureResult,
  type PopulationResult,
  type SampleAncestry,
  type ShareResult,
  type SampleInfo,
} from "../api/client";

/** Where a person's answers come from: one sample, or a cohort whose answers come in member order. */
export type AncestryTarget = { sample: SampleInfo } | { user: string; cohortId: string };

export const percent = (x: number): string => {
  const p = x * 100;
  return p >= 99.5 ? "over 99 %" : p > 0 && p < 1 ? "under 1 %" : `${Math.round(p)} %`;
};

const count = (n: number | undefined): string => (n ?? 0).toLocaleString();

/** A mixture share under this sits behind "and N groups under 1 %" (the lead's 654778202). */
const MIN_LISTED_SHARE = 0.01;

/** The name a list shows: the API's `short_name`, else the name before its first bracket ("North-western European
 * (Utah residents of ...)" reads "North-western European"); the whole name goes on hover (the lead's 654778202: names
 * wrapped over eight lines). */
export function shortName(model: AncestryModel, id: string, name: string): string {
  const stated = model.groups.find((g) => g.id === id)?.short_name;
  if (stated) return stated;
  const cut = name.indexOf(" (");
  return cut > 0 ? name.slice(0, cut) : name;
}

/** The sentence that stays visible when a model's text folds. */
/** Whether a run can start: the files are here, or the first run downloads them. */
const canRun = (model: AncestryModel): boolean => model.installed || model.downloadable === true;

/** "12 MB", the size of the files a first run downloads. */
const downloadSize = (model: AncestryModel): string => {
  const mb = model.artefacts.reduce((sum, a) => sum + a.size_bytes, 0) / 1e6;
  return mb >= 1 ? `${Math.round(mb)} MB` : "under 1 MB";
};

const headlineOf = (model: AncestryModel): string => model.headline || model.caveats[0] || "";

/** How a distance stands against the limit within which a genome counts as close to the panel, in words a near case
 * reads as near (the lead's 654778202: the flag split one family, three of seven over a line drawn at 7.68). */
export function distanceWords(distance: number, threshold: number): string {
  const r = distance / threshold;
  return r <= 0.9 ? "within the panel's range" : r <= 1 ? "just within the panel's range"
    : r <= 1.1 ? "just beyond the panel's range" : "beyond the panel's range";
}

/** A small gauge of the distance against its limit, shown for everyone: 0 to one and a half times the limit, the
 * limit marked, the person's distance a dot (clamped at the end, with the number said). */
function DistanceGauge(props: { distance: number; threshold: number }) {
  const end = () => props.threshold * 1.5;
  const at = (x: number) => `${Math.min(100, (x / end()) * 100)}%`;
  const words = () => distanceWords(props.distance, props.threshold);
  return (
    <div class="ancestry-gauge" title={`Distance ${props.distance.toFixed(2)}; close up to ${props.threshold.toFixed(2)}`}>
      <span class="ancestry-gauge-track" role="img" aria-label={`Distance to the panel ${props.distance.toFixed(2)}, ${words()}`}>
        <span class="ancestry-gauge-near" style={{ width: at(props.threshold) }} />
        <span class="ancestry-gauge-limit" style={{ left: at(props.threshold) }} />
        <span class={`ancestry-gauge-dot${props.distance > props.threshold ? " beyond" : ""}`} style={{ left: at(props.distance) }} />
      </span>
      <span class="ancestry-gauge-words">Distance {props.distance.toFixed(1)} of {props.threshold.toFixed(1)}: {words()}</span>
    </div>
  );
}

/** True while the window is a phone's (the lead's 654778202: 11,000 px of tab on a phone). */
function useNarrow(query = "(max-width: 700px)"): () => boolean {
  const [narrow, setNarrow] = createSignal(false);
  onMount(() => {
    const m = window.matchMedia(query);
    setNarrow(m.matches);
    const on = (e: MediaQueryListEvent) => setNarrow(e.matches);
    m.addEventListener("change", on);
    onCleanup(() => m.removeEventListener("change", on));
  });
  return narrow;
}

/** Colours a group keeps everywhere within one model, both people included (Anton, 2026-12-24, of commercial
 * ancestry pages: "they are usually more colorful"). Assigned in the order groups first appear in the answers, so a
 * page's leading groups get the first, most distinct colours; a 13th group reuses the first. */
const PALETTE = ["#2e9e44", "#e8572a", "#3a78c9", "#d0598f", "#c9a227", "#7b4fc4", "#1aa3a3", "#b8473e", "#5b6abf",
                 "#8c5a3c", "#4f9a7f", "#e08a1e"];

/** A group's colour, and its place in the one order every person's ring and list follow. */
export type Colours = ((group: string) => string) & { rank: (group: string) => number };

/** Regions, by the panels' broad-group codes, worded where the result gives no name of its own. */
const REGION_WORDS: Record<string, string> = {
  AFR: "African", AMR: "American", CSA: "Central and South Asian", SAS: "South Asian", EAS: "East Asian",
  EUR: "European", MID: "Middle Eastern and North African", OCE: "Oceanian",
};

/** A colour per group of one model, from every person's answer in the order they rank them. */
function modelColours(groupsInOrder: string[]): Colours {
  const assigned = new Map<string, string>();
  for (const g of groupsInOrder) if (!assigned.has(g)) assigned.set(g, PALETTE[assigned.size % PALETTE.length]);
  const order = [...assigned.keys()];
  return Object.assign((g: string) => assigned.get(g) ?? "#9aa3ad",
                       { rank: (g: string) => (assigned.has(g) ? order.indexOf(g) : order.length) });
}

/** A coloured square naming a group's colour, as a key beside its name. */
const Swatch = (props: { colour: string }) => (
  <span class="ancestry-swatch" style={{ background: props.colour }} aria-hidden="true" />
);

/** Whether a population model is finer than continents: its groups belong to a region that is not themselves. */
const isFine = (model: AncestryModel): boolean => !model.show_populations && model.groups.some((g) => g.region && g.region !== g.id);

/** The leading group of a model whose groups may head the page, with how sure the placement is. */
const placement = (words: PopulationResult["confidence_words"]): string => (words ? `, a ${words} placement` : "");

/** What a genome outside the panel is told in place of a population; the HTML report says the same (`ancestry_report.NOT_CLOSE_NOTE`). */
const NOT_CLOSE_NOTE = "Most of the world's peoples are not in the panel. This genome lies too far from every population that is, "
  + "so naming the nearest one would point to the wrong people.";

/** A population model's answer, read three ways (the lead's 654709595, from both public genomes' real results):
 * - a model finer than continents: the broad group alone leads, for everyone, and the nearest populations are folded
 *   under Technical details; `close_to_panel: false` also takes the person off the map. The panel lacks most peoples, so
 *   a Ukrainian read "North-western European 92 %" and a Romanian "Tuscan 89 %" (Anton, 2026-12-25: "going to granular
 *   shows users some shit"; the lead's plan, 654954972).
 * - `close_to_panel: true`: the first population is the answer.
 * - `close_to_panel: null` (the superpopulation model measures no distance): `confident` decides. */
function PopulationAnswer(props: { result: PopulationResult; model: AncestryModel; colours: Colours; regionOf: (label: string) => string | null }) {
  const r = () => props.result;
  const top = () => r().ranked.slice(0, 5);
  const notClose = () => r().close_to_panel === false;
  const unsure = () => r().close_to_panel === null && r().confident === false;
  const muted = () => notClose() || unsure() || r().confidence_words === "weak";
  const leads = () => props.model.show_populations === true;
  const broad = () => r().broad_group_name || r().broad_group;
  /** The listed populations under their region, regions in the order of their share (the result's own
   * `broad_groups` where it gives them, else the sum of the listed rows); one region alone still gets its heading. */
  const regions = () => {
    const byRegion = new Map<string, PopulationResult["ranked"]>();
    for (const row of top()) {
      const region = props.regionOf(row.label) ?? "";
      byRegion.set(region, [...(byRegion.get(region) ?? []), row]);
    }
    const stated = new Map((r().broad_groups ?? []).map((g) => [g.group, g]));
    return [...byRegion.entries()].map(([region, rows]) => ({
      region, rows,
      name: stated.get(region)?.name ?? REGION_WORDS[region] ?? region,
      share: stated.get(region)?.probability ?? rows.reduce((sum, row) => sum + row.probability, 0),
    })).sort((a, b) => b.share - a.share);
  };
  const showRegions = () => !leads() && regions().some((g) => g.region) && r().ranked.length > 1;
  /** The distance, the ranked populations and the positions read; folded for a model finer than continents. */
  const details = () => (
    <>
      <Show when={r().distance != null && r().distance_threshold}>
        <DistanceGauge distance={r().distance!} threshold={r().distance_threshold!} />
      </Show>
      <Show when={broad() && !isFine(props.model) && !leads() && r().ranked.length > 1}>
        <p class="ancestry-broad">{muted() ? "Broad group of the nearest populations" : "Broad group"}: {broad()}</p>
      </Show>
      <Show when={r().ranked.length > 1 || muted() || isFine(props.model)}>
        <h6 class="ancestry-list-head">{leads() ? `Closest of ${props.model.groups.length} reference groups` : isFine(props.model) ? `Nearest of the panel's ${props.model.groups.length} populations` : muted() ? "Nearest populations" : "Populations in the panel, most likely first"}</h6>
        <For each={regions()}>
          {(group) => (
            <>
              <Show when={showRegions()}>
                <div class="ancestry-region"><span>{group.name || "Other"}</span><span>{percent(group.share)}</span></div>
              </Show>
              <ol class="ancestry-ranked">
                <For each={group.rows}>
                  {(row) => (
                    <li>
                      <span class="ancestry-name" title={row.name}><Swatch colour={props.colours(row.label)} />{row.short_name || shortName(props.model, row.label, row.name)}</span>
                      <span class="ancestry-bar" role="img" aria-label={percent(row.probability)}>
                        <span class="ancestry-fill" style={{ width: `${Math.max(1, row.probability * 100)}%`, background: props.colours(row.label) }} />
                      </span>
                      <span class="ancestry-value">{percent(row.probability)}</span>
                    </li>
                  )}
                </For>
              </ol>
            </>
          )}
        </For>
      </Show>
      <Show when={r().sites}>
        <details class="ancestry-small"><summary>Positions read</summary>
        <p class="muted ancestry-markers">Positions: {count(r().sites!.used)} of the panel's {count(r().sites!.panel)} used,
          {" "}{count(r().sites!.observed)} read from the file and {count(r().sites!.absent_read_as_reference)} taken as the
          reference where the file is silent.</p></details>
      </Show>
    </>
  );
  return (
    <div class={`ancestry-population${muted() ? " ancestry-muted" : ""}`}>
      <Switch>
        <Match when={isFine(props.model)}>
          <p class="ancestry-lead">Broad group: <strong>{broad() || "not known"}</strong>.{notClose() ? " This model cannot say more about this genome." : ""}</p>
          <Show when={notClose()}>
            <details class="ancestry-small"><summary>What this means</summary><p class="ancestry-note">{NOT_CLOSE_NOTE}</p></details>
          </Show>
        </Match>
        <Match when={leads()}>
          <p class={`ancestry-lead${r().confidence_words === "weak" ? " ancestry-weak" : ""}`}>Closest reference group: <strong title={top()[0]?.name}>{top()[0]?.name ?? "none"}</strong>
            {top()[0] ? `, ${percent(top()[0].probability)}` : ""}<span title={r().confidence_reading}>{placement(r().confidence_words)}</span>.</p>
          <Show when={r().reading}><p class="ancestry-reading">{r().reading}</p></Show>
          {/* A weak placement's reading ends on this very sentence. */}
          <Show when={r().confidence_reading && !(r().reading ?? "").includes(r().confidence_reading!)}><p class="ancestry-note">{r().confidence_reading}</p></Show>
          <Show when={r().note}><p class="ancestry-note">{r().note}</p></Show>
        </Match>
        <Match when={unsure()}>
          <p class="ancestry-lead ancestry-not-close"><i class="compass outline icon" aria-hidden="true" />
            <strong>No confident answer.</strong> The groups below are the most likely ones, not an answer.</p>
          <Show when={r().note}><p class="ancestry-note">{r().note}</p></Show>
        </Match>
        <Match when={true}>
          <p class="ancestry-lead">Closest in the panel: <strong title={top()[0]?.name}>{top()[0] ? top()[0].short_name || shortName(props.model, top()[0].label, top()[0].name) : "none"}</strong>
            {top()[0] ? ` (${percent(top()[0].probability)})` : ""}.</p>
          <Show when={r().note}><p class="ancestry-note">{r().note}</p></Show>
        </Match>
      </Switch>
      <Show when={isFine(props.model)} fallback={details()}>
        <details class="ancestry-small"><summary>Technical details</summary>{details()}</details>
      </Show>
    </div>
  );
}

/** gnomAD's three European groups, shown as one share with the three folded, as the HTML report does
 * (`ancestry_report.merged_shares`): the fit read a Ukrainian as 17 % "Finnish" and a Romanian as 24 % "Ashkenazi
 * Jewish" (Anton, 2026-12-25: no fine group in the open). The sum and its range are the server's (`coarse_shares`);
 * an older result has none, so it is added up here, without a range: the parts' ranges do not add up. */
const EUROPEAN_GROUPS = ["nfe", "fin", "asj"];
const EUROPEAN = "eur";
type Share = MixtureResult["shares"][number];
const bySize = (rows: Share[]) => [...rows].sort((a, b) => b.share - a.share);
const servedWhole = (result: MixtureResult) => result.coarse_shares?.find((entry) => entry.members.length > 1);
const europeanParts = (result: MixtureResult) => {
  const members = servedWhole(result)?.members ?? EUROPEAN_GROUPS;
  return bySize(result.shares.filter((row) => members.includes(row.group)));
};
function mergedShares(result: MixtureResult): Share[] {
  const rows = result.shares, parts = europeanParts(result), served = servedWhole(result);
  if (!parts.length) return bySize(rows);
  const whole: Share = { ...parts[0], group: EUROPEAN, name: "like gnomAD's European groups together", short_name: "European",
                         share: served?.share ?? parts.reduce((sum, row) => sum + row.share, 0), low: served?.low ?? null, high: served?.high ?? null };
  return bySize([whole, ...rows.filter((row) => !parts.includes(row))]);
}

/** The shares in the model's one order (`Colours.rank`), so a colour stands in the same place for every person (Anton,
 * 2026-12-25: "why red is first in livia and second in anton"). */
const inOneOrder = (rows: Share[], colours: Colours) => [...rows].sort((a, b) => colours.rank(a.group) - colours.rank(b.group));

/** One person's shares as a ring (Anton, 2026-12-25: "do you think it can be diagram instead of bars?"), clockwise from
 * the top in the model's one order; the list beside it names the colours and holds the numbers. */
function ShareRing(props: { rows: Share[]; colours: Colours; small?: boolean }) {
  const R = 40, around = 2 * Math.PI * R;
  const arcs = () => {
    const total = props.rows.reduce((sum, row) => sum + row.share, 0) || 1;
    let at = 0;
    return props.rows.map((row) => { const from = at; at += row.share / total; return { row, from, part: row.share / total }; });
  };
  return (
    <svg class={`ancestry-ring${props.small ? " ancestry-ring-small" : ""}`} viewBox="0 0 100 100" role="img"
         aria-label={props.rows.map((row) => `${row.name} ${percent(row.share)}`).join(", ")}>
      <For each={arcs()}>
        {({ row, from, part }) => (
          <circle cx="50" cy="50" r={R} fill="none" stroke={props.colours(row.group)} stroke-width="19"
                  stroke-dasharray={`${Math.max(0.4, part * around - (part < 1 ? 1 : 0))} ${around}`} stroke-dashoffset={-from * around}
                  transform="rotate(-90 50 50)"><title>{`${row.name}: ${percent(row.share)}`}</title></circle>
        )}
      </For>
    </svg>
  );
}

function ShareRow(props: { row: Share; model: AncestryModel; colour: string }) {
  const row = props.row;
  return (
            <li>
              <span class="ancestry-name" title={row.name}><Swatch colour={row.share > 0 ? props.colour : "#d4d8dd"} />{row.short_name || shortName(props.model, row.group, row.name)}</span>
              <span class="ancestry-value">{percent(row.share)}
                <Show when={row.low !== null && row.high !== null}>
                  <small> ({percent(row.low ?? 0)} to {percent(row.high ?? 0)})</small>
                </Show>
              </span>
            </li>
  );
}

/** A mixture model's answer. Each share's name comes from the server ("like gnomAD's non-Finnish European group"),
 * and the model's `reading` sentence (a share is no evidence of that ancestry) always stands beside the
 * shares: the model's headline above every person is shorter. */
function MixtureAnswer(props: { result: MixtureResult; model: AncestryModel; colours: Colours }) {
  const r = () => props.result;
  const shares = () => inOneOrder(mergedShares(r()), props.colours);
  const parts = () => europeanParts(r());
  const shown = () => shares().filter((row) => row.share >= 0.005);
  const listed = () => shares().filter((row) => row.share >= MIN_LISTED_SHARE);
  const small = () => shares().filter((row) => row.share < MIN_LISTED_SHARE);
  return (
    <div class="ancestry-mixture">
      <Show when={r().reading}><p class="ancestry-reading">{r().reading}</p></Show>
      <Show when={r().converged === false}>
        <p class="ancestry-stale"><i class="exclamation triangle icon" aria-hidden="true" />The fit did not settle: read
          these shares as rough.</p>
      </Show>
      <Show when={r().note}><p class="ancestry-note">{r().note}</p></Show>
      <div class="ancestry-shares">
        <ShareRing rows={shown()} colours={props.colours} />
        <ul class="ancestry-ranked ancestry-key">
          <For each={listed()}>
            {(row) => <ShareRow row={row} model={props.model} colour={props.colours(row.group)} />}
          </For>
        </ul>
      </div>
      <Show when={parts().length}>
        <details class="ancestry-small">
          <summary>How the European share was fitted</summary>
          <p class="ancestry-note">gnomAD's reference has three European groups and none from eastern or south-eastern Europe. People from there are fitted partly as Finnish or Ashkenazi Jewish without being either, so only the sum is shown first.</p>
          <ul class="ancestry-ranked ancestry-key">
            <For each={parts()}>
              {(row) => <ShareRow row={row} model={props.model} colour={props.colours(EUROPEAN)} />}
            </For>
          </ul>
        </details>
      </Show>
      <Show when={small().length}>
        <details class="ancestry-small">
          <summary>and {small().length} {small().length === 1 ? "group" : "groups"} under 1 %</summary>
          <ul class="ancestry-ranked ancestry-key">
            <For each={small()}>
          {(row) => <ShareRow row={row} model={props.model} colour={props.colours(row.group)} />}
            </For>
          </ul>
        </details>
      </Show>
      <details class="ancestry-small"><summary>Positions read</summary>
      <p class="muted ancestry-markers">Positions: {count(r().markers.used)} of the table's {count(r().markers.in_table)}
        {" "}used, {count(r().markers.called)} read from the file and {count(r().markers.restored)} taken as the reference
        where the file is silent; {count(r().markers.absent)} left out.</p></details>
    </div>
  );
}

/** A share in percent to one decimal: "1.8". */
const tenths = (x: number): string => (Math.round(x * 1000) / 10).toFixed(1);
const rangeWords = (r: ShareResult): string => `${tenths(r.low)} to ${tenths(r.high)} %`;

/** The end of the one scale everyone's share is drawn on: 4 %, or the next whole percent above the highest range. */
const scaleEnd = (results: ShareResult[]): number =>
  Math.max(4, ...results.flatMap((r) => [r.high, ...r.comparison.map((g) => g.share)]).map((x) => Math.ceil(x * 100 - 1e-9))) / 100;

/** A share model's answers (the Neanderthal share; the lead's 655436319): a row per person on one scale, in the cohort's own
 * order and never ranked, each range a bar and the estimate a dot, the groups' means as lines through every row. One
 * genome's error is larger than the differences between people, so the ranges are seen to overlap and the `reading`
 * stands above them (unless the card has said it already, `readingSaid`). `other` is what a person without an answer gets in place of a bar. The HTML report draws the same
 * (`ancestry_report.share_scale`). */
function ShareScale(props: { rows: { label: string; result?: ShareResult; under?: JSX.Element; other?: JSX.Element }[]; end: number; readingSaid?: boolean }) {
  const results = () => props.rows.flatMap((row) => (row.result ? [row.result] : []));
  const groups = () => [...(results()[0]?.comparison ?? [])].sort((a, b) => b.share - a.share);
  const at = (x: number) => `${Math.min(100, (x / props.end) * 100)}%`;
  const ticks = () => {
    const whole = Math.round(props.end * 100), step = Math.ceil(whole / 6);
    return Array.from({ length: Math.floor(whole / step) + 1 }, (_, i) => i * step);
  };
  const overlap = () => results().length > 1 && Math.max(...results().map((r) => r.low)) <= Math.min(...results().map((r) => r.high));
  return (
    <div class="ancestry-share">
      <Show when={!props.readingSaid && results()[0]?.reading}><p class="ancestry-reading">{results()[0].reading}</p></Show>
      <div class="ancestry-share-rows">
        <For each={props.rows}>
          {(row) => (
            <div class="ancestry-share-row">
              <Show when={row.label}><span class="ancestry-share-name">{row.label}</span></Show>
              <Show when={row.result} fallback={<div class="ancestry-share-other">{row.other}</div>}>
                {(r) => (
                  <>
                    <span class="ancestry-share-value"><strong>{tenths(r().share)} %</strong> <small>({rangeWords(r())})</small></span>
                    <span class="ancestry-share-track" role="img" aria-label={`${row.label ? `${row.label}: ` : ""}about ${tenths(r().share)} %, range ${rangeWords(r())}`}>
                      <For each={groups()}>{(g, i) => <span class="ancestry-share-mean" style={{ left: at(g.share), "border-color": PALETTE[i()] }} />}</For>
                      <span class="ancestry-share-range" style={{ left: at(r().low), width: at(r().high - r().low) }} />
                      <span class="ancestry-share-dot" style={{ left: at(r().share) }} />
                    </span>
                    <Show when={row.under || r().note}>
                      <div class="ancestry-share-under">{row.under}<Show when={r().note}><p class="ancestry-note">{r().note}</p></Show></div>
                    </Show>
                  </>
                )}
              </Show>
            </div>
          )}
        </For>
        <div class="ancestry-share-row ancestry-share-axis" aria-hidden="true">
          <Show when={props.rows.some((row) => row.label)}><span class="ancestry-share-name" /></Show>
          <span class="ancestry-share-value" />
          <span class="ancestry-share-track"><For each={ticks()}>{(t) => <span style={{ left: at(t / 100) }}>{t} %</span>}</For></span>
        </div>
      </div>
      <Show when={overlap()}><p class="ancestry-note">All these ranges overlap, so the numbers cannot tell who has more.</p></Show>
      <p class="ancestry-note">The dot is the estimate and the bar is this method's own error; methods that read other
        positions can give about 1 percentage point more. The dashed lines are the averages of present-day groups, measured the same way:</p>
      <ul class="ancestry-share-groups">
        <For each={groups()}>
          {(g, i) => <li><span class="ancestry-share-key" style={{ "border-color": PALETTE[i()] }} aria-hidden="true" />{g.name}: <strong>{tenths(g.share)} %</strong> <small>({count(g.people)} people)</small></li>}
        </For>
      </ul>
      <details class="ancestry-small"><summary>Positions read</summary>
        <For each={props.rows.filter((row) => row.result)}>
          {(row) => { const m = row.result!.markers; return (
            <p class="muted ancestry-markers">{row.label ? `${row.label}: ` : "Positions: "}{count(m.used)} of the table's {count(m.in_table)} used,
              {" "}{count(m.called)} read from the file and {count(m.restored)} taken as the reference where the file is silent; {count(m.absent)} left out.</p>
          ); }}
        </For>
      </details>
    </div>
  );
}

/** Why a stored answer is out of date. */
const StaleNote = (props: { reason?: string }) => (
  <p class="ancestry-stale"><i class="exclamation triangle icon" aria-hidden="true" />{props.reason === "model"
    ? "The model has changed since this was computed: run it again for the model's answer as it is now."
    : props.reason === "inputs"
      ? "Computed from another model's answer that has changed since: run it again."
    : props.reason === "file"
      ? "Computed before this file last changed: run it again for an answer about the file as it is."
      : "Computed before this file or the model last changed: run it again for a current answer."}</p>
);

/** A share model's result where the person has one. */
const shareOf = (answer: AncestryAnswer | undefined, refusal: string | null): ShareResult | undefined =>
  !refusal && answer?.status === "computed" && answer.result && "comparison" in answer.result ? answer.result : undefined;

function AnswerCell(props: { model: AncestryModel; answer: AncestryAnswer | undefined; refusal: string | null; scaleEnd: number;
                             loading: boolean; readOnly: boolean; busy: boolean; onRun: () => void; colours: Colours }) {
  const regionOf = (label: string) => props.model.groups.find((g) => g.id === label)?.region ?? null;
  const a = () => props.answer;
  return (
    <div class="ancestry-cell">
      <Switch fallback={<p class="muted">{props.loading ? "Reading the stored answers…" : "No answer from the server for this model."}</p>}>
        <Match when={props.refusal}>
          <p class="muted">{props.refusal}</p>
        </Match>
        <Match when={!canRun(props.model) && a()?.status !== "computed" && a()?.status !== "not_assessed"}>
          <p class="muted">{a()?.reason || "This model's files are not on this machine."}</p>
        </Match>
        <Match when={a()?.status === "not_assessed"}>
          <p class="muted">Not assessed: {a()?.reason || "no reason given"}</p>
        </Match>
        <Match when={a()?.status === "not_computed" || a()?.status === "not_installed"}>
          <p class="muted">Not computed yet.
            <Show when={props.model.installed} fallback={` The first run downloads the model's files (${downloadSize(props.model)}).`}>
              <Show when={a()?.reason}> {a()?.reason}</Show>
            </Show></p>
          <Show when={!props.readOnly && (!props.model.installed || !a()?.reason)}>
            <button type="button" class="ui mini teal button" disabled={props.busy} onClick={() => props.onRun()}>
              <i class="play icon" aria-hidden="true" />Run
            </button>
          </Show>
        </Match>
        <Match when={a()?.status === "computed" && a()?.result}>
          <Show when={a()?.stale}>
            <StaleNote reason={a()?.stale_reason} />
          </Show>
          <Switch>
            <Match when={props.model.kind === "population"}>
              <PopulationAnswer result={a()!.result as PopulationResult} model={props.model} colours={props.colours} regionOf={regionOf} />
            </Match>
            <Match when={props.model.kind === "mixture"}>
              <MixtureAnswer result={a()!.result as MixtureResult} model={props.model} colours={props.colours} />
            </Match>
            <Match when={props.model.kind === "share"}>
              <ShareScale rows={[{ label: "", result: a()!.result as ShareResult }]} end={props.scaleEnd} readingSaid />
            </Match>
          </Switch>
          <Show when={a()?.computed_at}>
            <p class="muted ancestry-when">Computed {new Date(a()!.computed_at!).toLocaleDateString()}</p>
          </Show>
        </Match>
      </Switch>
    </div>
  );
}

/** A model's title and its one visible sentence; the description, the other caveats and the reference fold under
 * it (the lead's 654778202: four paragraphs of text before the first result). */
/** What this ancestry is good for and what it is not (Anton, 2026-12-25: "clearly explain to the user"); the HTML report says the same
 *  (`ancestry_section.html.j2`). The 99 of 100 is docs/ANCESTRY.md's measured broad group on held-out panel people. */
function Scope() {
  return (
    <ul class="ancestry-scope">
      <li><strong>Good enough for polygenic scores.</strong> They need only the continental group, to choose the people a score is compared with. In our test the method behind it named the right group for about 99 of 100 people.</li>
      <li><strong>Not a match for commercial ancestry services on countries and regions.</strong> Those compare a genome with far more people. The public panel used here has about 3,300, and many peoples are missing from it. For a European genome a second model adds one group learned from 96 people from Ukraine; it stands for eastern Europe as a whole, and Romanians still have no group of their own.</li>
    </ul>
  );
}

function ModelAbout(props: { model: AncestryModel; reading?: string }) {
  // `reading`: the sentence already in sight beside the answers, which neither the headline nor the fold says again.
  const rest = () => props.model.caveats.filter((c) => c !== headlineOf(props.model) && c !== props.reading);
  return (
    <>
      <h4 class="ui header ancestry-title">{props.model.title}</h4>
      <Show when={headlineOf(props.model) && !props.reading}>
        <p class="ancestry-headline"><i class="info circle icon" aria-hidden="true" />{headlineOf(props.model)}</p>
      </Show>
      <details class="ancestry-about">
        <summary>How this model works and its limits</summary>
        <For each={props.model.plain ?? []}>{(text) => <p>{text}</p>}</For>
        <Show when={props.model.tested?.length}>
          <table class="ancestry-tested">
            <thead><tr><th scope="col">Tested</th><th scope="col">People</th><th scope="col">Result</th></tr></thead>
            <tbody><For each={props.model.tested}>{(t) => <tr><th scope="row">{t.tested}</th><td>{t.people}</td><td>{t.result}</td></tr>}</For></tbody>
          </table>
        </Show>
        <details class="ancestry-small"><summary>The full account of this model</summary>
        <p>{props.model.description}</p>
        <Show when={props.model.details}>
          {(d) => (
            <dl class="ancestry-details">
              <For each={[["How it works", d().method], ["Made from", d().training], ["How it was tested", d().validation],
                          ["How well it did", d().accuracy], ["Where it goes wrong", d().fails_on]].filter(([, text]) => text)}>
                {([head, text]) => <><dt>{head}</dt><dd>{text}</dd></>}
              </For>
            </dl>
          )}
        </Show>
        <Show when={rest().length}>
          <ul class="ancestry-caveats"><For each={rest()}>{(c) => <li><i class="info circle icon" aria-hidden="true" />{c}</li>}</For></ul>
        </Show>
        <p class="muted ancestry-reference">Reference: {props.model.reference.name}
          {props.model.reference.licence ? `, ${props.model.reference.licence}` : ""}
          <Show when={props.model.reference.source}>{" · "}<a href={props.model.reference.source} target="_blank" rel="noopener">source</a></Show></p>
        </details>
      </details>
    </>
  );
}

/** One model's answer for one person in a line, for the phone's card: the leading population with the distance
 * gauge, or the mixture's ring and its two largest shares; else why there is none. */
function SummaryLine(props: { model: AncestryModel; answer: AncestryAnswer | undefined; refusal: string | null; colours: Colours }) {
  const a = () => props.answer;
  const pop = () => a()?.result as PopulationResult;
  const mix = () => a()?.result as MixtureResult;
  const top = () => pop().ranked[0];
  const shares = () => mergedShares(mix()).filter((row) => row.share >= MIN_LISTED_SHARE);
  return (
    <Switch fallback={<p class="muted">{a()?.status === "not_computed" ? "Not computed yet." : a()?.reason || "No answer."}</p>}>
      <Match when={props.refusal}><p class="muted">{props.refusal}</p></Match>
      <Match when={a()?.status === "computed" && a()?.result && props.model.kind === "population"}>
        <p class={`ancestry-summary${pop().confidence_words === "weak" ? " ancestry-weak" : ""}`}>
          <Show when={!isFine(props.model)} fallback={<>Broad group: <strong>{pop().broad_group_name || pop().broad_group || "not known"}</strong></>}>
          <Show when={top()}><Swatch colour={props.colours(top().label)} /></Show>
          {pop().close_to_panel === null && pop().confident === false ? "No confident answer; most likely: " : ""}
          <strong title={top()?.name}>{top() ? top().short_name || shortName(props.model, top().label, top().name) : "none"}</strong>
          {top() ? ` (${percent(top().probability)}${placement(pop().confidence_words)})` : ""}
          </Show>
        </p>
        <Show when={props.model.show_populations && pop().reading}><p class="ancestry-reading">{pop().reading}</p></Show>
        <Show when={props.model.show_populations && pop().note}><p class="ancestry-note">{pop().note}</p></Show>
      </Match>
      <Match when={props.model.kind === "share" && shareOf(a(), props.refusal)}>
        {(r) => (
          <>
            <p class="ancestry-summary">About <strong>{tenths(r().share)} %</strong> ({rangeWords(r())})</p>
            <Show when={r().reading}><p class="ancestry-reading">{r().reading}</p></Show>
          </>
        )}
      </Match>
      <Match when={props.model.kind === "mixture" && a()?.status === "computed" && a()?.result}>
        <div class="ancestry-summary-ring">
          <ShareRing rows={inOneOrder(shares(), props.colours)} colours={props.colours} small />
          <p class="ancestry-summary">
            <For each={inOneOrder(shares().slice(0, 2), props.colours)}>
              {(row, i) => <>{i() ? ", " : ""}<span title={row.name}><Swatch colour={props.colours(row.group)} />{row.short_name || shortName(props.model, row.group, row.name)}</span> {percent(row.share)}</>}
            </For>
          </p>
        </div>
      </Match>
    </Switch>
  );
}

/** The Ancestry tab (Anton, 2026-12-24: "ancestry tab in results with possible models"): one block per model, its
 * title and one sentence visible, the rest of its text folded under it, then each person's answer; on a phone one card
 * per person with a line per model (the lead's 654778202). */
export function AncestryTab(props: { target: AncestryTarget; members: { id: string; label: string }[]; readOnly: boolean }) {
  const [models] = createResource(listAncestryModels);
  const [answers, { refetch }] = createResource(() => props.target, getAncestry);
  const [job, setJob] = createSignal<JobView | null>(null);
  const [error, setError] = createSignal<string | null>(null);
  const [intervals, setIntervals] = createSignal(false);
  const narrow = useNarrow();
  let stop: (() => void) | null = null;
  onCleanup(() => stop?.());

  const running = () => { const j = job(); return j !== null && !finishedJob(j); };
  const answerOf = (memberIndex: number, modelId: string): { answer?: AncestryAnswer; refusal: string | null } => {
    const list: SampleAncestry[] = answers() ?? [];
    const person = list.find((p) => p.sample_id === props.members[memberIndex].id) ?? list[memberIndex];
    return { answer: person?.models.find((m) => m.id === modelId), refusal: person?.species_refusal ?? null };
  };
  const run = async (ids: string[]) => {
    setError(null);
    try {
      const started = await startAncestry(props.target, ids, intervals());
      setJob(started);
      stop?.();
      stop = followJob(started.job_id, setJob, (last) => { if (last) setJob(last); void refetch(); });
    } catch (e) {
      setError(String((e as Error).message));
    }
  };
  /** One model's colours and order: a population model's groups as every person's answer ranks them, the first person's
   * first; a mixture's by what they add up to over everyone. */
  const coloursOf = (model: AncestryModel): Colours => {
    const order: string[] = [];
    const sums = new Map<string, number>();
    props.members.forEach((_, i) => {
      const result = answerOf(i, model.id).answer?.result;
      if (!result) return;
      if ("ranked" in result) order.push(...result.ranked.map((row) => row.label));
      else if ("shares" in result) for (const row of mergedShares(result)) if (row.share > 0) sums.set(row.group, (sums.get(row.group) ?? 0) + row.share);
    });
    order.push(...[...sums].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([group]) => group));
    return modelColours(order);
  };
  const personOf = (i: number): SampleAncestry | undefined =>
    (answers() ?? []).find((p) => p.sample_id === props.members[i].id) ?? (answers() ?? [])[i];
  /** The models in reading order: the population model that is the default for the given people (for a cohort, for most of
   * them) first, then the other population model; the rest keep the server's order. */
  const ordered = (members: number[]): AncestryModel[] => {
    const votes = members.map((i) => personOf(i)?.default_population_model).filter(Boolean);
    const place = (m: AncestryModel) => m.kind === "population" ? -1 - votes.filter((v) => v === m.id).length : 0;
    return [...(models() ?? [])].sort((a, b) => place(a) - place(b));
  };
  const everyoneIndex = () => props.members.map((_, i) => i);
  /** Why the European model, which would lead for a person, cannot run here. */
  const reasons = () => everyoneIndex().flatMap((i) => {
    const reason = personOf(i)?.default_population_reason;
    return reason ? [{ label: props.members[i].label, reason }] : [];
  });
  /** The people a model's map can show: never those of a model whose group stands for a wide area (`show_populations`), else those whose genome is close to the panel, where the panel has places. */
  const mapped = (model: AncestryModel): { label: string; result: PopulationResult }[] =>
    model.kind !== "population" || model.show_populations || placesOf(model).length === 0 ? [] : props.members.flatMap((member, i) => {
      const { answer, refusal } = answerOf(i, model.id);
      return !refusal && answer?.status === "computed" && answer.result && (answer.result as PopulationResult).close_to_panel !== false ? [{ label: member.label, result: answer.result as PopulationResult }] : [];
    });
  /** A share model's results, everyone's, and the end of the scale they share. */
  const sharesOf = (model: AncestryModel): ShareResult[] => model.kind !== "share" ? [] : props.members.flatMap((_, i) => {
    const { answer, refusal } = answerOf(i, model.id);
    return shareOf(answer, refusal) ?? [];
  });
  const cell = (model: AncestryModel, i: number, colours: Colours) => (
    <AnswerCell model={model} answer={answerOf(i, model.id).answer} refusal={answerOf(i, model.id).refusal} scaleEnd={scaleEnd(sharesOf(model))}
                loading={answers.loading} readOnly={props.readOnly} busy={running()} onRun={() => void run([model.id])} colours={colours} />
  );
  /** Everyone's share on one scale; a person without one keeps their cell (why, and Run) in the row. */
  const everyone = (model: AncestryModel) => (
    <ShareScale end={scaleEnd(sharesOf(model))} rows={props.members.map((member, i) => {
      const { answer, refusal } = answerOf(i, model.id), result = shareOf(answer, refusal);
      return { label: member.label, result, under: result && answer?.stale ? <StaleNote reason={answer.stale_reason} /> : undefined,
               other: result ? undefined : cell(model, i, coloursOf(model)) };
    })} />
  );
  const runnable = () => (models() ?? []).filter(canRun)
    .filter(({ id }) => props.members.some((_, i) => {
      const { answer, refusal } = answerOf(i, id);
      if (refusal || !answer) return false;
      return answer.status === "computed" ? answer.stale : answer.status === "not_installed" || (answer.status === "not_computed" && !answer.reason);
    })).map((m) => m.id);

  return (
    <div class="ancestry-tab">
      <Scope />
      <Show when={models.error || answers.error}>
        <div class="ui negative message">The ancestry models could not be read: {String((models.error ?? answers.error)?.message ?? "")}</div>
      </Show>
      <Show when={!props.readOnly && (models() ?? []).some(canRun)}>
        <div class="ancestry-controls">
          <button type="button" class="ui teal button" disabled={running() || answers.loading || runnable().length === 0} onClick={() => void run(runnable())}>
            <i class="play icon" aria-hidden="true" />{answers.loading ? "Reading the stored answers…" : runnable().length ? "Run the models not computed yet or out of date" : "Every model that can run here is computed"}
          </button>
          <label class="ancestry-intervals">
            <input type="checkbox" checked={intervals()} onChange={(e) => setIntervals(e.currentTarget.checked)} />
            {" "}With uncertainty ranges for the shares (8 to 17 minutes per genome instead of about half a minute)
          </label>
          <Show when={job()}>
            <span class={`ui label ${running() ? "blue" : job()!.status === "succeeded" ? "green" : "orange"}`}>
              {running() ? "Running" : job()!.status}
            </span>
          </Show>
        </div>
      </Show>
      <Show when={error()}><div class="ui negative message">{error()}</div></Show>
      <For each={reasons()}>
        {(r) => <p class="ancestry-note">{props.members.length > 1 ? `${r.label}: ` : ""}{r.reason}</p>}
      </For>
      <Show when={!narrow()} fallback={
        <>
          <For each={props.members}>
            {(member, i) => (
              <section class="ui segment ancestry-card">
                <h4 class="ui header">{member.label}</h4>
                <For each={ordered([i()])}>
                  {(model) => (
                    <div class="ancestry-card-row">
                      <h5>{model.title}</h5>
                      <SummaryLine model={model} answer={answerOf(i(), model.id).answer} refusal={answerOf(i(), model.id).refusal} colours={coloursOf(model)} />
                      <details class="ancestry-card-more">
                        <summary>All of it</summary>
                        {cell(model, i(), coloursOf(model))}
                      </details>
                    </div>
                  )}
                </For>
              </section>
            )}
          </For>
          <For each={(models() ?? []).filter((m) => mapped(m).length > 0)}>
            {(model) => (
              <section class="ui segment ancestry-card">
                <h4 class="ui header">{model.title} on a map</h4>
                <AncestryMap model={model} people={mapped(model)} colours={coloursOf(model)} />
              </section>
            )}
          </For>
          <For each={props.members.length > 1 ? (models() ?? []).filter((m) => sharesOf(m).length > 0) : []}>
            {(model) => (
              <section class="ui segment ancestry-card">
                <h4 class="ui header">{model.title}, everyone on one scale</h4>
                {everyone(model)}
              </section>
            )}
          </For>
          <section class="ui segment ancestry-card ancestry-card-models">
            <h4 class="ui header">About the models</h4>
            <For each={ordered(everyoneIndex())}>{(model) => <div class="ancestry-card-row"><ModelAbout model={model} /></div>}</For>
          </section>
        </>
      }>
        <For each={ordered(everyoneIndex())}>
          {(model) => { const colours = () => coloursOf(model); return (
            <section class="ui segment ancestry-model">
              <ModelAbout model={model} reading={sharesOf(model)[0]?.reading} />
              <Show when={mapped(model).length > 0}><AncestryMap model={model} people={mapped(model)} colours={colours()} /></Show>
              <Show when={sharesOf(model).length === 0} fallback={everyone(model)}>
              <div class="ancestry-people">
                <For each={props.members}>
                  {(member, i) => (
                    <div class="ancestry-person">
                      <h5>{member.label}</h5>
                      {cell(model, i(), colours())}
                    </div>
                  )}
                </For>
              </div>
              </Show>
            </section>
          ); }}
        </For>
      </Show>
      <Show when={models() && models()!.length === 0}>
        <p class="muted">No ancestry model is known to this installation.</p>
      </Show>
    </div>
  );
}

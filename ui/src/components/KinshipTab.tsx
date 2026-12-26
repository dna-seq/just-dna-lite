import { createMemo, createResource, createSignal, For, onCleanup, Show } from "solid-js";
import {
  finishedJob,
  followJob,
  getCohortKinship,
  getKinshipVocabulary,
  startKinship,
  type JobView,
  type KinshipPair,
  type SampleInfo,
} from "../api/client";
import { Notice } from "./Fomantic";

/** A sample's family role as a small label (Anton, 2026-12-24: "labels for it in samples"), worded by the server's
 * vocabulary; nothing when no role is given, and the role's id when the vocabulary cannot be read. */
export function FamilyLabel(props: { sample: SampleInfo | undefined }) {
  const [vocabulary] = createResource(() => (props.sample?.family_role ? true : undefined), getKinshipVocabulary);
  const role = () => props.sample?.family_role ?? "";
  const words = () => (vocabulary.error ? undefined : vocabulary()?.family_roles.find((r) => r.id === role())?.label) ?? role().replace(/_/g, " ");
  const family = () => props.sample?.family_id ?? "";
  return (
    <Show when={role()}>
      <span class="ui mini basic purple label family-label" title={family() ? `Family ${family()}` : "Role in the family, from the sample's details"}>
        <i class="sitemap icon" aria-hidden="true" />{words()}
        <Show when={family()}><span class="family-label-id">{family()}</span></Show>
      </span>
    </Show>
  );
}

const number = (x: number | null, digits: number): string => (x === null || x === undefined ? "not stated" : x.toFixed(digits));

const capital = (words: string): string => words.charAt(0).toUpperCase() + words.slice(1);

/** The estimated relation in the server's words. An estimate that can only understate how related two people are says
 * so: "at least …", or, where it found no relation or the closest one there is, what that leaves open. */
function relationWords(p: KinshipPair): string {
  const words = p.estimated_relation_words || "no relation named";
  if (!p.lower_bound || !p.estimated_relation || p.estimated_relation === "duplicate_or_identical_twin") return words;
  return p.estimated_relation === "unrelated" ? `${words}, as far as these files can show; they may be closer` : `at least ${words}`;
}

/** What the DNA says, with the numbers behind it on hover. */
function DnaCell(props: { pair: KinshipPair }) {
  const p = () => props.pair;
  const detail = () =>
    `Kinship coefficient ${number(p().kinship, 3)}; share of sites where they share no letter (IBS0) ${number(p().ibs0, 4)}; `
    + (p().sites === null ? "sites not stated" : `${(p().sites ?? 0).toLocaleString()} sites compared`)
    + (p().region ? `; ${p().region}` : "");
  return (
    <Show when={p().status === "computed"} fallback={
      <span class="muted">{p().status === "not_computed" ? "Not estimated yet" : "Could not be estimated"}
        <Show when={p().reason}><br /><small>{p().reason}</small></Show>
      </span>
    }>
      <span title={detail()}>{capital(relationWords(p()))}</span>
      <br /><small class="muted">kinship {p().lower_bound ? "at least " : ""}{number(p().kinship, 3)}</small>
      <For each={p().notes}>{(note) => <><br /><small class="muted">{note}</small></>}</For>
    </Show>
  );
}

/** How close a relation is, for its colour (one hue, darker the closer), and its name short enough for a cell. */
const CLOSENESS: Record<string, { step: number; short: string }> = {
  unrelated: { step: 0, short: "unrelated" },
  third_degree: { step: 1, short: "3rd degree" },
  second_degree: { step: 2, short: "2nd degree" },
  first_degree: { step: 3, short: "1st degree" },
  full_siblings: { step: 3, short: "siblings" },
  parent_child: { step: 3, short: "parent, child" },
  duplicate_or_identical_twin: { step: 4, short: "same person" },
};
const LEGEND = ["Unrelated", "Third degree, such as cousins", "Second degree, such as a grandparent", "Parent and child, or siblings", "The same person, or identical twins"];

/** Everyone against everyone: in each cell the kinship number the DNA gives and the relation it means, a disagreement
 * with the family labels in red; a click opens the pair below (Anton, 2026-12-26: "a heatmap with relatedness in cell
 * and colors"). Unrelated people have their number too, near 0. */
function KinshipMap(props: { members: string[]; pairs: KinshipPair[]; label: (id: string) => string; chosen: KinshipPair | undefined; onChoose: (p: KinshipPair) => void }) {
  const pairOf = (a: string, b: string) => props.pairs.find((p) => (p.a === a && p.b === b) || (p.a === b && p.b === a));
  const cell = (row: string, column: string) => {
    const p = pairOf(row, column);
    if (!p) return <td class="self" />;
    const known = p.status === "computed" && p.kinship !== null;
    const close = CLOSENESS[p.estimated_relation ?? ""];
    const words = known ? close?.short ?? p.estimated_relation_words : p.status === "not_computed" ? "not yet" : "no answer";
    const disagrees = p.agreement === "disagrees";
    const title = `${props.label(row)} and ${props.label(column)}: ${known ? relationWords(p) : p.reason || "not estimated yet"}${disagrees ? `. ${p.agreement_words}` : ""}`;
    return (
      <td>
        <button type="button" class="kinship-cell" classList={{ [`closeness-${close?.step ?? 0}`]: known, "no-answer": !known, disagrees }}
                aria-pressed={props.chosen === p} aria-label={title} title={title} onClick={() => props.onChoose(p)}>
          <b>{known ? `${p.lower_bound ? "≥ " : ""}${p.kinship!.toFixed(2).replace("-0.00", "0.00").replace("-", "−")}` : "–"}</b>
          <small>{words}<Show when={disagrees}> <i class="exclamation triangle icon" aria-hidden="true" /></Show></small>
        </button>
      </td>
    );
  };
  return (
    <>
      <div class="kinship-map-scroll">
        <table class="kinship-map" aria-label="Relatedness of every pair">
          <thead><tr><td /><For each={props.members}>{(id) => <th scope="col">{props.label(id)}</th>}</For></tr></thead>
          <tbody>
            <For each={props.members}>
              {(row) => <tr><th scope="row">{props.label(row)}</th><For each={props.members}>{(column) => <>{cell(row, column)}</>}</For></tr>}
            </For>
          </tbody>
        </table>
      </div>
      <p class="kinship-legend">
        <For each={LEGEND}>{(words, i) => <span><i class={`swatch closeness-${i()}`} aria-hidden="true" />{words}</span>}</For>
        <Show when={props.pairs.some((p) => p.agreement === "disagrees")}>
          <span><i class="swatch disagrees" aria-hidden="true" />The family labels say otherwise</span>
        </Show>
      </p>
      <p class="muted">
        The number is the kinship coefficient: about 0.25 for a parent and child or for siblings, near 0 for unrelated
        people, and below 0 when their ancestries differ. Click a cell for the pair.
      </p>
    </>
  );
}

const fromWords: Record<KinshipPair["expected_from"], string> = {
  pedigree_links: "from the father and mother fields",
  family_roles: "from the family roles",
  "": "",
};

/** What the labels expect of a pair, and from which of them. */
const LabelCell = (props: { pair: KinshipPair }) => (
  <Show when={props.pair.expected_relation_words} fallback={<span class="muted">No label</span>}>
    {capital(props.pair.expected_relation_words)}
    <Show when={fromWords[props.pair.expected_from]}><br /><small class="muted">{fromWords[props.pair.expected_from]}</small></Show>
  </Show>
);

const AgreementCell = (props: { pair: KinshipPair }) => (
  <span class="kinship-agreement">
    <Show when={props.pair.agreement === "disagrees"}><i class="exclamation triangle icon" aria-hidden="true" /></Show>
    <Show when={props.pair.agreement === "agrees"}><i class="check icon" aria-hidden="true" /></Show>
    <Show when={props.pair.status !== "not_computed"} fallback={<span class="muted">Not checked yet</span>}>
      {props.pair.agreement_words || (props.pair.agreement === "not_assessed" ? "Could not tell" : <span class="muted">Nothing to check</span>)}
    </Show>
  </span>
);

const pairKey = (p: KinshipPair): string => `${p.a} ${p.b}`;

/** A cohort's Family tab: a map of everyone against everyone, every pair of members, what the DNA says against what the labels expect, a disagreement in
 * red (the lead's 654808743, item 2). The answer's words are the server's, shown as given. */
export function KinshipTab(props: {
  user: string; cohortId: string; label: (id: string) => string; readOnly: boolean; memberCount: number;
  onOpenEditor?: () => void; onRunning?: (running: boolean) => void;
}) {
  const [kinship, { refetch }] = createResource(() => ({ user: props.user, cohortId: props.cohortId }),
                                               ({ user, cohortId }) => getCohortKinship(user, cohortId));
  const [job, setJob] = createSignal<JobView | null>(null);
  const [error, setError] = createSignal<string | null>(null);
  let stop: (() => void) | null = null;
  onCleanup(() => stop?.());
  const [starting, setStarting] = createSignal(false);
  // From the click until the answers are on the page: "Done" stood over "Not estimated yet" while they were read again.
  const running = () => { const j = job(); return starting() || (j !== null && (!finishedJob(j) || kinship.loading)); };

  const pairs = () => kinship()?.pairs ?? [];
  const notComputed = () => pairs().filter((p) => p.status === "not_computed").length;
  const anyLabel = () => pairs().some((p) => p.agreement !== "no_label" && p.expected_from);
  /** Disagreements first, then pairs the DNA names a relation for, then the rest, each in the server's order. */
  const ordered = createMemo(() => {
    const rank = (p: KinshipPair) =>
      p.agreement === "disagrees" ? 0 : p.agreement === "agrees" ? 1 : p.status === "computed" && p.estimated_relation && p.estimated_relation !== "unrelated" ? 2 : 3;
    return pairs().map((p, i) => ({ p, i })).sort((x, y) => rank(x.p) - rank(y.p) || x.i - y.i).map((x) => x.p);
  });

  // The pair opened below the map: the clicked one, else the first whose labels disagree with the DNA.
  const [picked, setPicked] = createSignal<string | null>(null);
  const chosen = () => pairs().find((p) => pairKey(p) === picked()) ?? pairs().find((p) => p.agreement === "disagrees");

  const run = async (force: boolean) => {
    setError(null);
    setStarting(true);
    try {
      const started = await startKinship(props.user, props.cohortId, force);
      setJob(started);
      props.onRunning?.(true);
      stop?.();
      stop = followJob(started.job_id, setJob, (last) => {
        if (last) setJob(last);
        props.onRunning?.(false);
        void refetch();
      });
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setStarting(false);
    }
  };

  return (
    <div class="kinship-tab">
      <Show when={kinship.error}>
        <Notice icon="exclamation circle" kind="negative">
          <p>The relatedness answers could not be read: {String(kinship.error?.message ?? kinship.error)}</p>
        </Notice>
      </Show>
      <Show when={props.memberCount < 2}>
        <Notice icon="users" kind="info"><p>Relatedness is about pairs: add at least two samples on the About cohort tab.</p></Notice>
      </Show>
      <p class="kinship-intro">
        Each pair of people in this cohort: how closely their DNA says they are related, and how the family labels in
        their details say they should be. Where the two disagree, the pair is red: a label may be wrong, or a sample
        swapped. Where the files cannot settle it, the pair says so and is not red.
        <Show when={props.onOpenEditor}>
          {" "}Labels are set in each sample's <button type="button" class="link-button" onClick={() => props.onOpenEditor!()}>Details</button>.
        </Show>
      </p>
      <Show when={!props.readOnly && props.memberCount >= 2}>
        <div class="kinship-controls">
          <Show when={notComputed() > 0 || pairs().length === 0}>
            <button type="button" class="ui teal button" disabled={running() || kinship.loading} onClick={() => void run(false)}>
              <i class="play icon" aria-hidden="true" />
              {notComputed() > 0 ? `Estimate the ${notComputed()} ${notComputed() === 1 ? "pair" : "pairs"} not estimated yet` : "Estimate the pairs not estimated yet"}
            </button>
          </Show>
          <Show when={pairs().some((p) => p.status === "computed")}>
            <button type="button" class="ui basic button" disabled={running()} onClick={() => void run(true)}>
              <i class="redo icon" aria-hidden="true" />Estimate every pair again
            </button>
          </Show>
          <Show when={job() || starting()}>
            <span class={`ui label ${running() ? "blue" : job()?.status === "succeeded" ? "green" : "orange"}`}>
              {running() ? "Running" : job()?.status === "succeeded" ? "Done" : job()?.status}
            </span>
            <Show when={!running() && job()?.error}><span class="muted">{job()?.error}</span></Show>
          </Show>
        </div>
      </Show>
      <Show when={error()}><Notice icon="exclamation circle" kind="negative"><p>{error()}</p></Notice></Show>
      <Show when={(kinship()?.disagreements ?? 0) > 0}>
        <p class="kinship-summary disagree">
          <i class="exclamation triangle icon" aria-hidden="true" />
          {kinship()!.disagreements} {kinship()!.disagreements === 1 ? "pair's labels disagree" : "pairs' labels disagree"} with what the DNA says.
        </p>
      </Show>
      <Show when={pairs().length > 0 && !anyLabel()}>
        <p class="muted">No pair has a family label to check: set family roles, or a father and mother, in the samples' details.</p>
      </Show>
      <Show when={pairs().length > 0}>
        <KinshipMap members={kinship()?.members ?? []} pairs={pairs()} label={props.label} chosen={chosen()} onChoose={(p) => setPicked(pairKey(p))} />
        <Show when={chosen()}>
          {(pair) => (
            <section class="kinship-detail" classList={{ disagrees: pair().agreement === "disagrees" }} aria-label="The chosen pair" aria-live="polite">
              <b>{props.label(pair().a)} and {props.label(pair().b)}</b>
              <dl>
                <dt>The DNA says</dt><dd><DnaCell pair={pair()} /></dd>
                <dt>The labels say</dt><dd><LabelCell pair={pair()} /></dd>
                <dt>Do they agree?</dt><dd><AgreementCell pair={pair()} /></dd>
              </dl>
            </section>
          )}
        </Show>
        <details class="kinship-list">
        <summary>Every pair as a list</summary>
        <table class="ui celled table kinship-table">
          <thead>
            <tr>
              <th>People</th>
              <th>The DNA says</th>
              <th>The labels say</th>
              <th>Do they agree?</th>
            </tr>
          </thead>
          <tbody>
            <For each={ordered()}>
              {(pair) => (
                <tr classList={{ "kinship-disagrees": pair.agreement === "disagrees", "kinship-agrees": pair.agreement === "agrees" }}>
                  <td data-label="People"><strong>{props.label(pair.a)}</strong> and <strong>{props.label(pair.b)}</strong></td>
                  <td data-label="The DNA says"><DnaCell pair={pair} /></td>
                  <td data-label="The labels say"><LabelCell pair={pair} /></td>
                  <td data-label="Do they agree?"><AgreementCell pair={pair} /></td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
        </details>
      </Show>
    </div>
  );
}

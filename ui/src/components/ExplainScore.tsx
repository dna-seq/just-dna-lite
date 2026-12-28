import { createEffect, createResource, createSignal, For, on, onCleanup, Show } from "solid-js";
import { getLocalModelSettings, getPrsQuestion, getPrsVariants, streamLocalAnswer, type CohortPrsScore, type PrsReading } from "../api/client";

/** The assistants a report's rows offer too (`report_logic.AI_EXPLAIN_ASSISTANTS`): each opens with the question filled in. */
const ASSISTANTS = [
  ["ChatGPT", "https://chatgpt.com/?q="],
  ["Claude", "https://claude.ai/new?q="],
  ["Perplexity", "https://www.perplexity.ai/search?q="],
  ["Grok", "https://grok.com/?q="],
] as const;

/** Explain one person's result for one score (the old PRS tab's *Explain*): by an assistant on the web, which opens in
 * a new tab with the question filled in and gets nothing until its link is clicked, or by the model the user runs,
 * whose answer is shown here as plain text. The question is just-prs's own and can be read whole first. The local
 * model is not offered on a public demo, where its settings are hidden. */
export function ExplainScore(props: { scores: CohortPrsScore[]; members: string[]; label: (id: string) => string; reading?: PrsReading }) {
  const [settings] = createResource(getLocalModelSettings);
  const model = () => (settings.error ? undefined : settings());
  /** Whom and what can be asked about: only a result that is there. */
  const people = () => props.members.filter((m) => scoresOf(m).length > 0);
  const scoresOf = (member: string) => props.scores.filter((s) => s.results[member] && s.results[member]?.source !== "not_for_species");
  const [pickedPerson, setPerson] = createSignal("");
  const [pickedScore, setScore] = createSignal("");
  const person = () => (people().includes(pickedPerson()) ? pickedPerson() : (people()[0] ?? ""));
  const score = () => {
    const own = scoresOf(person());
    // A result with a percentile says the most, so it is the first offered.
    return (own.find((s) => s.pgs_id === pickedScore()) ?? own.find((s) => s.results[person()]?.percentile !== null) ?? own[0])?.pgs_id ?? "";
  };
  const [answer, setAnswer] = createSignal("");
  const [writer, setWriter] = createSignal("");
  const [state, setState] = createSignal<"idle" | "asking" | "done" | "stopped">("idle");
  const [problem, setProblem] = createSignal<string | null>(null);
  const [question, setQuestion] = createSignal<string | null>(null);
  const [top, setTop] = createSignal(100);
  const [fetching, setFetching] = createSignal<string | null>(null);
  let fetcher: AbortController | null = null;
  const stopFetch = () => { fetcher?.abort(); fetcher = null; setFetching(null); };
  let running: AbortController | null = null;
  const reset = () => {
    running?.abort();
    running = null;
    setAnswer(""); setWriter(""); setProblem(null); setQuestion(null); setState("idle");
  };
  // An answer is about one person's one score: choosing another drops it.
  createEffect(on(() => `${person()}|${score()}`, reset, { defer: true }));
  onCleanup(() => { running?.abort(); fetcher?.abort(); });

  // Read for the person and score chosen, so a link carries it before the click: a tab opened after a wait is blocked.
  const [linked] = createResource(() => (person() && score() ? { person: person(), score: score() } : null),
                                  (of) => getPrsQuestion(of.person, of.score, props.reading));
  const linkText = () => (linked.error || linked.loading ? null : (linked()?.question ?? null));

  const showQuestion = async () => {
    if (question() !== null) { setQuestion(null); return; }
    const about = `${person()}|${score()}`;
    try {
      const text = await getPrsQuestion(person(), score(), props.reading);
      if (about === `${person()}|${score()}`) setQuestion(text.question);
    } catch (failure) {
      setProblem(String((failure as Error).message));
    }
  };
  const ask = async () => {
    running?.abort();
    const mine = new AbortController();
    running = mine;
    setAnswer(""); setWriter(""); setProblem(null); setState("asking");
    try {
      const { question: text } = await getPrsQuestion(person(), score(), props.reading);
      if (mine.signal.aborted) return;
      await streamLocalAnswer(text, mine.signal, setWriter, (piece) => { if (running === mine) setAnswer((so) => so + piece); });
      if (running === mine) setState("done");
    } catch (failure) {
      if (running !== mine || mine.signal.aborted) return;
      setProblem(String((failure as Error).message));
      setState("idle");
    }
  };
  const download = async (format: "csv" | "parquet") => {
    const mine = (fetcher = new AbortController());
    setProblem(null); setFetching(score());
    try {
      const { name, file } = await getPrsVariants(person(), score(), top(), format, props.reading, mine.signal);
      if (fetcher !== mine) return;
      const address = URL.createObjectURL(file);
      const link = Object.assign(document.createElement("a"), { href: address, download: name });
      link.click();
      setTimeout(() => URL.revokeObjectURL(address), 60_000);
    } catch (failure) {
      if (fetcher === mine) setProblem(String((failure as Error).message));
    } finally {
      if (fetcher === mine) { fetcher = null; setFetching(null); }
    }
  };
  const stop = () => { running?.abort(); running = null; setState("stopped"); };
  return (
    <Show when={people().length > 0}>
      <div class="explain-score">
          <div class="explain-score-controls">
            <b>Explain this result</b>
            <Show when={people().length > 1}>
              <select class="ui dropdown" aria-label="Whose result to explain" value={person()} onChange={(event) => setPerson(event.currentTarget.value)}>
                <For each={people()}>{(m) => <option value={m}>{props.label(m)}</option>}</For>
              </select>
            </Show>
            <Show when={scoresOf(person()).length > 1}>
              <select class="ui dropdown" aria-label="Which score to explain" value={score()} onChange={(event) => setScore(event.currentTarget.value)}>
                <For each={scoresOf(person())}>{(s) => <option value={s.pgs_id}>{s.pgs_id} {s.trait}</option>}</For>
              </select>
            </Show>
            <Show when={linkText()}>
              {(text) => (
                <For each={ASSISTANTS}>
                  {([name, address]) => (
                    <a class="ui small basic violet button" href={address + encodeURIComponent(text())} target="_blank" rel="noopener noreferrer"
                       title={`Opens ${name} in a new tab with the question filled in. Nothing is sent until you click.`}>{name}</a>
                  )}
                </For>
              )}
            </Show>
            <Show when={model()?.available && model()?.configured}>
            <Show when={state() !== "asking"} fallback={
              <button type="button" class="ui small button" onClick={stop}><i class="stop icon" aria-hidden="true" />Stop</button>
            }>
              <button type="button" class="ui small violet button" onClick={() => void ask()}>
                <i class="microchip icon" aria-hidden="true" />{state() === "idle" ? "Local model" : "Ask the local model again"}
              </button>
            </Show>
            </Show>
            <button type="button" class="link-button" aria-expanded={question() !== null} onClick={() => void showQuestion()}>
              {question() === null ? "Show the question" : "Hide the question"}
            </button>
          </div>
          <small class="muted">
            About {props.label(person())}'s result for {score()}. The question holds the result, no DNA letters and no name.
            <Show when={model()?.available}>
              {" "}<Show when={model()?.configured} fallback={<>To ask a model you run yourself, set its address under <b>Local model</b> on the Reports tab.</>}>The local model is at {model()?.base_url}.</Show>
            </Show>
          </small>
          <div class="explain-score-controls prs-variants">
            <b>What moves this score</b>
            <select aria-label="How many variants to download" onChange={(event) => setTop(Number(event.currentTarget.value))}>
              <For each={[100, 500, 2000, 0]}>{(n) => <option value={n} selected={n === top()}>{n === 0 ? "All variants" : `The ${n.toLocaleString("en")} that matter most`}</option>}</For>
            </select>
            <Show when={fetching() === null} fallback={
              <>
                <span role="status"><i class="notched circle loading icon" aria-hidden="true" />Reading the genome for {fetching()}. This can take a minute.</span>
                <button type="button" class="ui small button" onClick={stopFetch}><i class="stop icon" aria-hidden="true" />Stop</button>
              </>
            }>
              <button type="button" class="ui small basic teal button" onClick={() => void download("csv")}
                      title="A table for a spreadsheet: each variant, its weight, the copies this person has and what it adds to the score.">
                <i class="download icon" aria-hidden="true" />CSV</button>
              <button type="button" class="ui small basic teal button" onClick={() => void download("parquet")} title="The same table as a Parquet file.">
                <i class="download icon" aria-hidden="true" />Parquet</button>
            </Show>
          </div>
          <Show when={question()}>{(text) => <pre class="explain-score-question">{text()}</pre>}</Show>
          <Show when={problem()}><div class="ui negative message visible" role="alert">{problem()}</div></Show>
          <Show when={state() === "asking" && answer() === ""}>
            <p role="status"><i class="notched circle loading icon" aria-hidden="true" />Waiting for the model. A large one can take minutes to load.</p>
          </Show>
          <Show when={answer()}>
            <div class="explain-score-answer" aria-busy={state() === "asking"}>{answer()}</div>
            <small class="muted">
              {state() === "stopped" ? "Stopped, so the answer is not complete. " : ""}Written by {writer() || "the local model"}, not by just-dna-lite. A model can be wrong: check it against the numbers here.
            </small>
          </Show>
      </div>
    </Show>
  );
}

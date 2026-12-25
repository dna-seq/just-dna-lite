import { createEffect, createResource, createSignal, For, on, onCleanup, Show } from "solid-js";
import { getLocalModelSettings, getPrsQuestion, streamLocalAnswer, type CohortPrsScore } from "../api/client";

/** Explain one person's result for one score with the model the user runs (the old PRS tab's *Explain*): the question
 * is just-prs's own, shown whole before or after it is sent, and goes to the saved address only. The answer is shown
 * as plain text. Nothing is drawn on a public demo, where the settings are hidden. */
export function ExplainScore(props: { scores: CohortPrsScore[]; members: string[]; label: (id: string) => string }) {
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
  let running: AbortController | null = null;
  const reset = () => {
    running?.abort();
    running = null;
    setAnswer(""); setWriter(""); setProblem(null); setQuestion(null); setState("idle");
  };
  // An answer is about one person's one score: choosing another drops it.
  createEffect(on(() => `${person()}|${score()}`, reset, { defer: true }));
  onCleanup(() => running?.abort());

  const showQuestion = async () => {
    if (question() !== null) { setQuestion(null); return; }
    const about = `${person()}|${score()}`;
    try {
      const text = await getPrsQuestion(person(), score());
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
      const { question: text } = await getPrsQuestion(person(), score());
      if (mine.signal.aborted) return;
      await streamLocalAnswer(text, mine.signal, setWriter, (piece) => { if (running === mine) setAnswer((so) => so + piece); });
      if (running === mine) setState("done");
    } catch (failure) {
      if (running !== mine || mine.signal.aborted) return;
      setProblem(String((failure as Error).message));
      setState("idle");
    }
  };
  const stop = () => { running?.abort(); running = null; setState("stopped"); };
  return (
    <Show when={model()?.available && people().length > 0}>
      <div class="explain-score">
        <Show when={model()?.configured} fallback={
          <small class="muted">To have a result explained in words by a model you run yourself, set its address under <b>Local model</b> on the Reports tab.</small>
        }>
          <div class="explain-score-controls">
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
            <Show when={state() !== "asking"} fallback={
              <button type="button" class="ui small button" onClick={stop}><i class="stop icon" aria-hidden="true" />Stop</button>
            }>
              <button type="button" class="ui small violet button" onClick={() => void ask()}>
                <i class="microchip icon" aria-hidden="true" />{state() === "idle" ? "Explain with the local model" : "Explain again"}
              </button>
            </Show>
            <button type="button" class="link-button" aria-expanded={question() !== null} onClick={() => void showQuestion()}>
              {question() === null ? "Show the question" : "Hide the question"}
            </button>
          </div>
          <small class="muted">
            Explains {props.label(person())}'s result for {score()}. The question holds the result, no DNA letters and no name, and goes to {model()?.base_url}.
          </small>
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
        </Show>
      </div>
    </Show>
  );
}

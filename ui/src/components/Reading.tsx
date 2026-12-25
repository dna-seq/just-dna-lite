import { createSignal, For, Show, type JSX } from "solid-js";
import { startReading, type SampleInfo } from "../api/client";
import { Notice } from "./Fomantic";
import { readingOf, useJobs, type Reading } from "./jobsFeed";

const runs = (n: number) => `${n} ${n === 1 ? "run" : "runs"}`;
const names = (list: string[]) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);

/** Where the reading of one file stands, in a few words; null when it is read and nothing is wrong. */
export function readingWords(reading: Reading | null, isRead: boolean): string | null {
  if (reading?.state === "reading") return "Being read now";
  if (reading?.state === "queued") return reading.ahead > 0 ? `Waiting to be read, ${runs(reading.ahead)} first` : "Waiting to be read";
  if (reading?.state === "failed") return `Could not be read: ${reading.reason}`;
  return isRead ? null : "Not read yet";
}

/** What *Normalize* does, in the New analysis menu of a sample or a cohort, for *waiting* files nothing has read of *all*. */
export const normalizeWords = (waiting: number, all: number): string => {
  const what = "The step before every analysis: the file is read, filtered by quality and brought to GRCh38. It runs by itself after an upload.";
  if (waiting === 0) return `${what} Done${all > 1 ? " for everyone" : ""}: this does it again from the start.`;
  return waiting < all ? `${what} This does it for the ${waiting} of ${all} not read yet.` : what;
};

/** What is happening to files that have just arrived, over the tabs of a sample or a cohort: who is being read, who
 * waits and for how many runs, whose file could not be read and why, and a button for a file nothing is reading
 * (Anton, 2026-12-26, after uploading five genomes: "I do not see anything happening, I even do not see a way to run
 * it"). With everyone read it shows `children`, the next step, if there is one. */
export function ReadingNotice(props: {
  samples: SampleInfo[];
  label: (sampleId: string) => string;
  user: string;
  readOnly: boolean;
  onShowRuns: () => void;
  children?: JSX.Element;
}) {
  const feed = useJobs();
  const [busy, setBusy] = createSignal(false);
  const [problem, setProblem] = createSignal<string | null>(null);
  const people = () => props.samples.map((sample) => ({
    id: sample.sample_id, label: props.label(sample.sample_id), read: sample.normalized,
    reading: readingOf(feed.jobs(), sample.sample_id, sample.normalized),
  }));
  const reading = () => people().filter((p) => p.reading?.state === "reading");
  const queued = () => people().filter((p) => p.reading?.state === "queued");
  const failed = () => people().filter((p) => p.reading?.state === "failed");
  // Until the runs are listed nobody is called forgotten: the first answer may say they are being read.
  const idle = () => (feed.jobs() === undefined ? [] : people().filter((p) => !p.read && p.reading === null));
  const underWay = () => reading().length + queued().length;
  const ahead = () => Math.min(...queued().map((p) => (p.reading?.state === "queued" ? p.reading.ahead : 0)));
  const read = async (ids: string[]) => {
    setBusy(true);
    setProblem(null);
    try {
      await startReading(props.user, ids);
    } catch (error) {
      setProblem(String((error as Error).message));
    } finally {
      setBusy(false);
    }
  };
  const files = (n: number) => (n === 1 ? "1 file" : `${n} files`);
  return (
    <div class="reading-notice" aria-live="polite">
      <Show when={underWay() > 0}>
        <Notice icon="sync alternate loading" kind="info">
          <div class="header">Reading {files(underWay())} (normalization)</div>
          <p>
            <Show when={reading().length > 0}>{names(reading().map((p) => p.label))} {reading().length === 1 ? "is" : "are"} being read now. </Show>
            <Show when={queued().length > 0}>
              {names(queued().map((p) => p.label))} {queued().length === 1 ? "waits its turn" : "wait their turn"}
              <Show when={reading().length === 0 && ahead() > 0}> behind {runs(ahead())} already going</Show>.{" "}
            </Show>
            You can start an analysis now: it runs when the files are read.
          </p>
          <button type="button" class="ui small basic button" onClick={() => props.onShowRuns()}>
            <i class="history icon" aria-hidden="true" />Show the runs
          </button>
        </Notice>
      </Show>
      <Show when={failed().length > 0}>
        <Notice icon="exclamation circle" kind="negative">
          <div class="header">{files(failed().length)} could not be read</div>
          <ul class="reading-failures">
            <For each={failed()}>
              {(p) => <li><b>{p.label}</b>: {p.reading?.state === "failed" ? p.reading.reason : ""}</li>}
            </For>
          </ul>
          <Show when={!props.readOnly}>
            <button type="button" class="ui small red basic button" disabled={busy()} classList={{ loading: busy() }}
                    onClick={() => void read(failed().map((p) => p.id))}>
              <i class="redo icon" aria-hidden="true" />Try again
            </button>
          </Show>
        </Notice>
      </Show>
      <Show when={idle().length > 0 && !props.readOnly}>
        <Notice icon="hourglass half" kind="warning">
          <div class="header">{files(idle().length)} not read yet (normalization)</div>
          <p>{names(idle().map((p) => p.label))}: every analysis works on the file as the app has read it. An analysis started now reads it first.</p>
          <button type="button" class="ui small teal button" disabled={busy()} classList={{ loading: busy() }}
                  onClick={() => void read(idle().map((p) => p.id))}>
            <i class="play icon" aria-hidden="true" />Read {files(idle().length)} now
          </button>
        </Notice>
      </Show>
      <Show when={problem()}>
        <Notice icon="exclamation circle" kind="negative"><p>The reading did not start: {problem()}</p></Notice>
      </Show>
      <Show when={feed.jobs() !== undefined && underWay() + failed().length + idle().length === 0}>{props.children}</Show>
    </div>
  );
}

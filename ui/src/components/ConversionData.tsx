import { createMemo, createResource, createSignal, Show } from "solid-js";
import { cancelJob, downloadConversionData, finishedJob, getConversionData } from "../api/client";
import { Notice } from "./Fomantic";
import { doing, shareDone } from "./jobWords";
import { useJobs } from "./jobsFeed";

const gigabytes = (bytes: number): string => `${(bytes / 1e9).toFixed(1)} GB`;

/** Asks once for the data that converts a GRCh37 file or a genotyping-chip file, when one waits for it (issue 75): only a
 * terminal command fetched it, so in an installed app such a file could not be used. It never starts by itself, and the
 * files that waited are read by themselves once it is here. */
export function ConversionData(props: { label: (sampleId: string) => string; readOnly: boolean }) {
  const feed = useJobs();
  // Asked again when a reading or a download has ended: that is when a file starts or stops waiting.
  const ended = createMemo(() => (feed.jobs() ?? []).filter((job) => (job.kind === "normalize" || job.kind === "conversion_data")
    && finishedJob(job)).map((job) => job.job_id).join());
  const [data, { refetch }] = createResource(() => (props.readOnly || feed.jobs() === undefined ? undefined : `:${ended()}`), getConversionData);
  const [asked, setAsked] = createSignal(false);
  const [refused, setRefused] = createSignal<string | null>(null);
  const known = () => (data.error ? undefined : data.latest);
  const job = () => (feed.jobs() ?? []).find((j) => j.kind === "conversion_data" && !finishedJob(j));
  const waiting = () => known()?.waiting ?? [];
  const act = async (what: () => Promise<unknown>) => {
    setAsked(true);
    setRefused(null);
    try {
      await what();
    } catch (problem) {
      setRefused(String((problem as Error).message));
    }
    await Promise.all([feed.refetch(), refetch()]);
    setAsked(false);
  };
  const files = () => (waiting().length === 1 ? "1 file" : `${waiting().length} files`);
  return (
    <Show when={job() !== undefined || (known()?.ready === false && waiting().length > 0)}>
      <div class="conversion-data" role="status">
        <Notice icon={job() ? "download" : "exchange"} kind={job() ? "info" : "warning"}>
          <Show when={job()} fallback={
            <>
              <p>
                <b>{files()} cannot be read yet: {waiting().map(props.label).join(", ")}.</b>{" "}
                {waiting().length === 1 ? "It is" : "They are"} on an older map of the human genome or from a genotyping chip, and the app
                needs reference data to convert {waiting().length === 1 ? "it" : "them"}.
              </p>
              <p>
                This is one download of {gigabytes(known()?.download_bytes ?? 0)}, needed once. It takes about {gigabytes(known()?.disk_bytes ?? 0)} on
                this computer. {waiting().length === 1 ? "The file is" : "The files are"} then read by {waiting().length === 1 ? "itself" : "themselves"}.
              </p>
              <Show when={refused() ?? known()?.problem}>{(why) => <p class="field-failed">{why()}</p>}</Show>
              <button type="button" class="ui small teal button" classList={{ loading: asked() }} disabled={asked()}
                      onClick={() => void act(downloadConversionData)}>
                <i class="download icon" aria-hidden="true" />{known()?.problem ? "Download again" : "Download the conversion data"}
              </button>
            </>
          }>
            {(now) => (
              <>
                <p><b>Getting the conversion data.</b> {doing(now(), (id) => id)}. You can go on using the app.</p>
                <div class="ui tiny teal progress active"><div class="bar" style={{ width: `${Math.round(100 * (shareDone(now()) ?? 0))}%` }} /></div>
                <button type="button" class="ui mini basic button" disabled={asked()} title="Stops the download. Started again, it fetches what is still missing."
                        onClick={() => void act(() => cancelJob(now().job_id))}>
                  <i class="stop icon" aria-hidden="true" />Stop
                </button>
              </>
            )}
          </Show>
        </Notice>
      </div>
    </Show>
  );
}

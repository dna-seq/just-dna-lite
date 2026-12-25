import { createEffect, createResource, createSignal, For, Show } from "solid-js";
import {
  ApiError, changeSampleDetails, followJob, importFromZenodo, listSpecies, uploadSample, type SampleInfo, type Species,
} from "../api/client";

/** A sample this machine now holds, by its id. */
export type PlacedSample = Pick<SampleInfo, "sample_id" | "user" | "sample">;

/** What the server takes as a sample: a VCF, or a genotyping-chip export (`GET /api/samples/formats`). */
const ACCEPTED = ".vcf,.vcf.gz,.gz,.txt,.zip";
const HUMAN = "homo_sapiens";

/** The two ways a genome comes onto this machine, uploading files and importing a Zenodo record, with the species they
 * are of. The Sample editor and a cohort's About tab both show it (Anton, 2026-12-25: "There must be two alternative
 * paths: through cohorts and form sample editor"); in a cohort, `onPlaced` also makes the new samples its members.
 * An upload or import goes on when its view is closed, so what it brings still reaches `onPlaced`. */
export function SampleSources(props: {
  /** The folder the files go to. */
  folder: string;
  /** The species to start from (a cohort of dogs takes dogs); human without one. */
  species?: string | null;
  /** Called once per batch; its answer ends the message ("and to the cohort"), null when that part failed. */
  onPlaced: (placed: PlacedSample[]) => Promise<string | null>;
}) {
  const [known] = createResource(listSpecies);
  const species = (): Species[] => (known.error ? [] : (known() ?? []));
  const [chosen, setChosen] = createSignal<string | null>(null);
  const speciesId = () => chosen() ?? props.species ?? HUMAN;
  const [busy, setBusy] = createSignal<string | null>(null);
  const [importing, setImporting] = createSignal<string | null>(null);
  const [record, setRecord] = createSignal("");
  const [notes, setNotes] = createSignal<{ kind: "positive" | "negative"; text: string }[]>([]);
  const say = (kind: "positive" | "negative", text: string) => setNotes((all) => [...all, { kind, text }]);
  const message = (error: unknown) => String((error as Error).message);
  let picker: HTMLSelectElement | undefined;
  // The options come after the select is drawn, so its value is set again once they are there.
  createEffect(() => { species(); const id = speciesId(); if (picker) picker.value = id; });

  /** Save the chosen species on the new sample before anything reads it; human is what no species means. */
  const placeSpecies = async (sample: PlacedSample, id: string) => {
    const of = species().find((s) => s.id === id);
    if (id === HUMAN || of === undefined) return;
    await changeSampleDetails(sample as SampleInfo, { species: of.scientific_name });
  };
  const place = async (placed: PlacedSample[], id: string, from: string) => {
    for (const sample of placed) {
      try {
        await placeSpecies(sample, id);
      } catch (error) {
        say("negative", `The species of ${sample.sample} was not saved (${message(error)}): set it in the Sample editor, under Details, before an analysis.`);
      }
    }
    const names = placed.map((s) => s.sample).join(", ");
    const where = await props.onPlaced(placed);
    if (where === null) say("negative", `${names} ${placed.length === 1 ? "is" : "are"} on this machine now, but did not join the cohort. Add ${placed.length === 1 ? "it" : "them"} from the list of samples.`);
    else say("positive", `Added ${names}${from}${where}.`);
  };

  const upload = async (files: File[]) => {
    setNotes([]);
    const folder = props.folder, id = speciesId(), placed: PlacedSample[] = [];
    for (const [at, file] of files.entries()) {
      setBusy(files.length === 1 ? file.name : `${file.name} (${at + 1} of ${files.length})`);
      try {
        try {
          placed.push(await uploadSample(folder, file, false));
        } catch (error) {
          if (!(error instanceof ApiError && error.status === 409)) throw error;
          if (!window.confirm(`${folder} already has a sample named ${file.name}. Replace it?`)) continue;
          placed.push(await uploadSample(folder, file, true));
        }
      } catch (error) {
        say("negative", `${file.name} was not added: ${message(error)}`);
      }
    }
    if (placed.length > 0) await place(placed, id, "");
    setBusy(null);
  };

  // A record's address, DOI or number; the job's one entry names the sample it placed, or why not (closed record,
  // licence, no VCF, a file of that name already here).
  const importRecord = async () => {
    const text = record().trim();
    if (!text || importing()) return;
    setNotes([]);
    setImporting("starting");
    const id = speciesId();
    try {
      const started = await importFromZenodo(props.folder, text);
      setImporting(started.status);
      followJob(started.job_id, (job) => setImporting(job.status), (last) => {
        void (async () => {
          const entry = last?.samples?.[0];
          if (last?.status === "succeeded" && entry?.sample_id) {
            const [user, ...rest] = entry.sample_id.split("/");
            await place([{ sample_id: entry.sample_id, user, sample: rest.join("/") }], id, " from Zenodo");
            setRecord("");
          } else {
            say("negative", `Nothing was imported from ${text}: ${entry?.error ?? last?.error ?? "the import stopped without saying why"}`);
          }
          setImporting(null);
        })();
      });
    } catch (error) {
      setImporting(null);
      say("negative", `Nothing was imported from ${text}: ${message(error)}`);
    }
  };

  return (
    <div class="sample-sources">
      <div class="sample-sources-row">
        <label class="ui teal button upload-button" classList={{ loading: busy() !== null, disabled: busy() !== null }}>
          <i class="upload icon" aria-hidden="true" />Upload files
          <input type="file" accept={ACCEPTED} multiple disabled={busy() !== null}
                 onChange={(event) => {
                   const files = [...(event.currentTarget.files ?? [])];
                   event.currentTarget.value = "";
                   if (files.length > 0) void upload(files);
                 }} />
        </label>
        <form class="zenodo-import" onSubmit={(event) => { event.preventDefault(); void importRecord(); }}>
          <div class="ui action input">
            <input type="text" aria-label="Import from Zenodo: a record's address, DOI or number"
                   placeholder="Import from Zenodo: address, DOI or number"
                   value={record()} disabled={importing() !== null}
                   onInput={(event) => setRecord(event.currentTarget.value)} />
            <button type="submit" class="ui basic teal button" classList={{ loading: importing() !== null }}
                    disabled={importing() !== null || record().trim() === ""}>Import</button>
          </div>
        </form>
        <Show when={species().length > 0}>
          <label class="sample-species">Species
            <select ref={picker} class="ui compact dropdown" onChange={(event) => setChosen(event.currentTarget.value)}>
              <For each={species()}>{(s) => <option value={s.id}>{s.common_name.charAt(0).toUpperCase() + s.common_name.slice(1)}</option>}</For>
            </select>
          </label>
        </Show>
      </div>
      <p class="muted sample-sources-help" aria-live="polite">
        <Show when={busy()} fallback={
          <Show when={importing()} fallback={<>A VCF (.vcf, .vcf.gz) or a DNA test's raw data (.txt, .zip). Files are kept on this machine, in the folder {props.folder}.</>}>
            Fetching the Zenodo record ({importing()})… a whole genome takes a few minutes.
          </Show>}>
          Uploading {busy()}…
        </Show>
      </p>
      <For each={notes()}>{(n) => <div class={`ui ${n.kind} message`}>{n.text}</div>}</For>
    </div>
  );
}

import { createResource, createSignal, For, Show } from "solid-js";
import { SpeciesIcon } from "./SpeciesIcon";
import { changeSampleDetails, getSampleDetails, listSpecies, type SampleDetails, type SampleInfo, type Species } from "../api/client";
import { SaveNote, type SaveState } from "./CohortPanel";

// The suggestions the Reflex sample form offers (webui/src/webui/state.py: SPECIES_OPTIONS, REFERENCE_GENOMES,
// SEX_OPTIONS, TISSUE_OPTIONS). Each field stays free text, as the API stores it; these only fill the input's list.
// The species and its builds come from the server's own list (`GET /api/species`) when it has one; these are the fallback.
const SPECIES = ["Homo sapiens", "Mus musculus", "Rattus norvegicus", "Canis lupus familiaris", "Felis catus", "Danio rerio", "Other"];
const BUILDS = ["GRCh38", "T2T-CHM13v2.0", "GRCh37", "GRCm39", "GRCm38", "mRatBN7.2", "Rnor_6.0", "ROS_Cfam_1.0", "CanFam3.1",
                "Felis_catus_9.0", "Felis_catus_8.0", "GRCz11", "GRCz10", "custom"];
const SEXES = ["N/A", "Male", "Female", "Other"];
const TISSUES = ["Sample tissue", "Saliva", "Blood", "Buccal swab", "Skin", "Hair follicle", "Muscle", "Liver", "Brain", "Tumor",
                 "Cell line", "Other"];

type TextField = Exclude<keyof SampleDetails, "custom_fields" | "notes">;

const FIELDS: { key: TextField; label: string; options?: string[]; hint?: string }[] = [
  { key: "subject_id", label: "Person or subject" },
  { key: "sex", label: "Sex", options: SEXES },
  { key: "species", label: "Species", options: SPECIES },
  { key: "reference_genome", label: "Genome build, as the file declares it", options: BUILDS,
    hint: "Once the file is read, the build it was read on is the one used." },
  { key: "tissue", label: "Sample taken from", options: TISSUES },
  { key: "study_name", label: "Study" },
];

/** What a person typed into a sample's details and has not saved; held by the list above the form, by sample id, so a
 * search that rebuilds the list or the refresh a save causes never drops it (astra's review, 2026-12-22). */
export type DetailsDraft = Partial<SampleDetails>;

/** The draft left once a save of `sent` succeeded: a field still holding the text that was sent is saved; a field
 * typed again while the save was on its way keeps the newer text. */
export function draftAfterSave(draft: DetailsDraft, sent: DetailsDraft): DetailsDraft {
  const left: DetailsDraft = {};
  for (const [key, text] of Object.entries(draft) as [keyof SampleDetails, unknown][]) {
    if (!(key in sent) || JSON.stringify(text) !== JSON.stringify(sent[key])) Object.assign(left, { [key]: text });
  }
  return left;
}

/** A sample's details, the record the Reflex sample form edits (`GET`/`PATCH .../details`): read when opened, and
 * saved by Save, which sends only the fields that changed, so a field the other UI wrote meanwhile stays. */
export function SampleDetailsForm(props: {
  sample: SampleInfo; readOnly: boolean; justSaved?: boolean; onSaved?: () => void;
  draft: DetailsDraft; onDraft: (draft: DetailsDraft) => void;
}) {
  const [stored, { mutate }] = createResource(() => props.sample.sample_id, () => getSampleDetails(props.sample));
  const [known] = createResource(listSpecies);
  const knownSpecies = (): Species[] => (known.error ? [] : (known() ?? []));
  const edits = () => props.draft;
  const setEdits = (draft: DetailsDraft) => props.onDraft(draft);
  // A save refreshes the sample list, which builds this form again: the editor says it was just saved.
  const [state, setState] = createSignal<SaveState>(props.justSaved ? "saved" : "idle");
  const value = (key: TextField | "notes"): string => (edits()[key] as string | undefined) ?? stored()?.[key] ?? "";
  const set = (key: TextField | "notes", text: string) => {
    setState("idle");
    setEdits({ ...edits(), [key]: text });
  };
  const setCustom = (key: string, text: string) => {
    setState("idle");
    const custom = { ...(stored()?.custom_fields ?? {}), ...(edits().custom_fields ?? {}), [key]: text };
    setEdits({ ...edits(), custom_fields: custom });
  };
  const changed = (): Partial<SampleDetails> => {
    const now = stored();
    if (!now) return {};
    const out: Partial<SampleDetails> = {};
    for (const [key, text] of Object.entries(edits()) as [keyof SampleDetails, unknown][]) {
      if (JSON.stringify(text) !== JSON.stringify(now[key])) Object.assign(out, { [key]: text });
    }
    return out;
  };
  const save = async () => {
    const change = changed();
    if (Object.keys(change).length === 0) return;
    setState("saving");
    try {
      mutate(await changeSampleDetails(props.sample, change));
      const left = draftAfterSave(edits(), change);
      setEdits(left);
      setState(Object.keys(left).length === 0 ? "saved" : "idle");
      props.onSaved?.();
    } catch {
      setState("failed");
    }
  };
  // The species the field names now, by any of its names, so the builds offered and the note under it follow it.
  const chosen = (): Species | undefined => {
    const text = value("species").trim().toLowerCase().replace(/[\s_]+/g, " ");
    return knownSpecies().find((s) => [s.id.replace(/_/g, " "), s.scientific_name.toLowerCase(), s.common_name.toLowerCase(),
                                       `${s.common_name} (${s.scientific_name})`.toLowerCase()].includes(text));
  };
  const optionsFor = (field: { key: TextField; options?: string[] }): string[] | undefined => {
    if (field.key === "species" && knownSpecies().length > 0) return [...knownSpecies().map((s) => s.scientific_name), "Other"];
    if (field.key === "reference_genome" && chosen()) return chosen()!.assemblies;
    return field.options;
  };
  const speciesNote = (): string | undefined => {
    const text = value("species").trim();
    if (knownSpecies().length === 0 || !text || ["n/a", "unknown"].includes(text.toLowerCase())) return undefined;
    if (text.toLowerCase() === "other") return "No analysis exists for other species yet.";
    const found = chosen();
    if (!found) return "Not a species the app knows: nothing can be matched to it. Choose one from the list.";
    const can = found.capabilities;
    if (!can.annotation_modules && !can.prs && !can.predictions) return `Kept and read, but no analysis exists for ${found.common_name} genomes yet.`;
    return undefined;
  };
  const id = (key: string) => `${props.sample.sample_id}-${key}`.replace(/[^A-Za-z0-9_-]/g, "_");
  return (
    <div class="sample-details">
      <Show when={!stored.loading} fallback={<p class="muted"><i class="notched circle loading icon" />Reading the details…</p>}>
        <Show when={!stored.error} fallback={<p class="muted">The details could not be read: {String(stored.error?.message ?? stored.error)}</p>}>
          <form class="ui small form" onSubmit={(event) => { event.preventDefault(); void save(); }}>
            <div class="details-grid">
              <For each={FIELDS}>
                {(field) => (
                  <div class="field">
                    <label for={id(field.key)}>{field.label}</label>
                    <div classList={{ "species-field": field.key === "species" }}>
                      <Show when={field.key === "species" && value("species").trim()}>
                        <SpeciesIcon id={chosen()?.id ?? null} label={chosen()?.common_name ?? value("species")} size={26} />
                      </Show>
                      <input id={id(field.key)} type="text" value={value(field.key)} readOnly={props.readOnly}
                             list={optionsFor(field) ? id(`${field.key}-options`) : undefined}
                             onInput={(event) => set(field.key, event.currentTarget.value)} />
                    </div>
                    <Show when={optionsFor(field)}>
                      {(options) => <datalist id={id(`${field.key}-options`)}><For each={options()}>{(o) => <option value={o} />}</For></datalist>}
                    </Show>
                    <Show when={field.hint}><small class="muted">{field.hint}</small></Show>
                    <Show when={field.key === "species" && speciesNote()}>{(note) => <small class="muted species-note">{note()}</small>}</Show>
                  </div>
                )}
              </For>
              <For each={Object.keys(stored()?.custom_fields ?? {}).sort()}>
                {(key) => (
                  <div class="field">
                    <label for={id(`custom-${key}`)}>{key}</label>
                    <input id={id(`custom-${key}`)} type="text" readOnly={props.readOnly}
                           value={edits().custom_fields?.[key] ?? stored()?.custom_fields[key] ?? ""}
                           onInput={(event) => setCustom(key, event.currentTarget.value)} />
                  </div>
                )}
              </For>
            </div>
            <div class="field">
              <label for={id("notes")}>Notes</label>
              <textarea id={id("notes")} rows={3} value={value("notes")} readOnly={props.readOnly}
                        onInput={(event) => set("notes", event.currentTarget.value)} />
            </div>
            <Show when={!props.readOnly}>
              <div class="details-actions">
                <button type="submit" class="ui small primary button" disabled={Object.keys(changed()).length === 0 || state() === "saving"}>
                  Save details
                </button>
                <SaveNote state={state()} onRetry={() => void save()} />
              </div>
            </Show>
          </form>
        </Show>
      </Show>
    </div>
  );
}

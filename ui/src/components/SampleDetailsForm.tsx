import { createResource, createSignal, For, Show } from "solid-js";
import { SpeciesIcon } from "./SpeciesIcon";
import {
  ApiError, changeSampleDetails, getKinshipVocabulary, getSampleDetails, listSpecies, type SampleDetails, type SampleInfo, type Species,
} from "../api/client";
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

type FamilyField = "family_id" | "family_role" | "family_note" | "father" | "mother";
type TextField = Exclude<keyof SampleDetails, "custom_fields" | "notes" | FamilyField>;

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
  /** Every sample on this machine: a father or mother is picked from them, the sample's own folder first. */
  samples?: SampleInfo[];
}) {
  const [stored, { mutate }] = createResource(() => props.sample.sample_id, () => getSampleDetails(props.sample));
  const [known] = createResource(listSpecies);
  const knownSpecies = (): Species[] => (known.error ? [] : (known() ?? []));
  const edits = () => props.draft;
  const setEdits = (draft: DetailsDraft) => props.onDraft(draft);
  // A save refreshes the sample list, which builds this form again: the editor says it was just saved.
  const [state, setState] = createSignal<SaveState>(props.justSaved ? "saved" : "idle");
  /** Why the server refused the last save, and whether that save changed a father or mother. */
  const [refused, setRefused] = createSignal<{ why: string; parents: boolean } | null>(null);
  const [kinship] = createResource(
    () => (!stored.error && stored() && "family_role" in stored()! ? true : undefined), getKinshipVocabulary);
  const value = (key: TextField | FamilyField | "notes"): string => (edits()[key] as string | undefined) ?? stored()?.[key] ?? "";
  const set = (key: TextField | FamilyField | "notes", text: string) => {
    setState("idle");
    setEdits({ ...edits(), [key]: text });
  };
  const setCustom = (key: string, text: string) => {
    setState("idle");
    setEdits({ ...edits(), custom_fields: { ...custom(), [key]: text } });
  };
  /** The person's own fields as they would be saved: the draft holds all of them once one is changed, so a field
   * taken out of it is removed by Save. */
  const custom = (): Record<string, string> => edits().custom_fields ?? stored()?.custom_fields ?? {};
  const removedFields = () => Object.keys(stored()?.custom_fields ?? {}).filter((key) => !(key in custom())).sort();
  const removeCustom = (key: string) => {
    setState("idle");
    setEdits({ ...edits(), custom_fields: Object.fromEntries(Object.entries(custom()).filter(([k]) => k !== key)) });
  };
  const [newName, setNewName] = createSignal("");
  const [newText, setNewText] = createSignal("");
  /** Why the field being written cannot be added, or null. */
  const newProblem = (): string | null => {
    const name = newName().trim().toLowerCase();
    if (!name) return newText().trim() ? "Give the field a name." : null;
    const taken = [...FIELDS.map((f) => f.label), "Notes", ...Object.keys(custom())].find((n) => n.toLowerCase() === name);
    return taken ? `There is already a field named ${taken}.` : null;
  };
  /** Put the field being written into the form; false when it cannot be. Nothing written is nothing to add. */
  const addCustom = (): boolean => {
    if (newProblem()) return false;
    const name = newName().trim();
    if (!name) return true;
    setCustom(name, newText().trim());
    setNewName(""); setNewText("");
    return true;
  };
  const addOnEnter = (event: KeyboardEvent) => {
    if (event.key !== "Enter") return;
    event.preventDefault();       // Enter here adds the field; it does not save the form.
    addCustom();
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
    if (!addCustom()) return;     // a field written but not yet added is saved with the rest
    const change = changed();
    if (Object.keys(change).length === 0) return;
    setState("saving");
    setRefused(null);
    try {
      mutate(await changeSampleDetails(props.sample, change));
      const left = draftAfterSave(edits(), change);
      setEdits(left);
      setState(Object.keys(left).length === 0 ? "saved" : "idle");
      props.onSaved?.();
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setRefused({ why: named(e.message), parents: "father" in change || "mother" in change });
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
  // The family fields come with the server's relatedness features: a server without them sends none, and the
  // section is not offered (a field it does not know would be refused on Save).
  const hasFamily = () => stored() !== undefined && "family_role" in (stored() as object);
  const roles = () => (kinship.error ? [] : (kinship()?.family_roles ?? []));
  /** The samples a parent may be: never this one; its own folder first, then the rest, each by its name. */
  const parentChoices = (): SampleInfo[] => {
    const others = (props.samples ?? []).filter((s) => s.sample_id !== props.sample.sample_id);
    const name = (s: SampleInfo) => (s.label ?? s.sample).toLowerCase();
    return others.sort((x, y) => Number(x.user !== props.sample.user) - Number(y.user !== props.sample.user) || name(x).localeCompare(name(y)));
  };
  const sampleName = (s: SampleInfo) => (s.user === props.sample.user ? (s.label ?? s.sample) : `${s.label ?? s.sample} (${s.user})`);
  /** A refusal with each sample's name in place of its id, as the lists above show it. */
  const named = (why: string): string => {
    const known = [...(props.samples ?? [])].sort((x, y) => y.sample_id.length - x.sample_id.length);
    const text = known.reduce((t, s) => t.replaceAll(s.sample_id, sampleName(s)), why);
    return text.charAt(0).toUpperCase() + text.slice(1);
  };
  /** Families already named on this machine, offered as the family field's suggestions. */
  const families = () => [...new Set((props.samples ?? []).map((s) => s.family_id ?? "").filter((f) => f))].sort();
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
              <For each={Object.keys(custom()).sort()}>
                {(key) => (
                  <div class="field">
                    <label for={id(`custom-${key}`)}>{key}</label>
                    <div class="custom-field">
                      <input id={id(`custom-${key}`)} type="text" readOnly={props.readOnly} value={custom()[key] ?? ""}
                             onInput={(event) => setCustom(key, event.currentTarget.value)} />
                      <Show when={!props.readOnly}>
                        <button type="button" class="ui small icon button" aria-label={`Remove the field ${key}`} title="Remove this field"
                                onClick={() => removeCustom(key)}><i class="trash alternate outline icon" aria-hidden="true" /></button>
                      </Show>
                    </div>
                  </div>
                )}
              </For>
            </div>
            <Show when={!props.readOnly}>
              <For each={removedFields()}>
                {(key) => (
                  <p class="muted">The field {key} is removed when you save.{" "}
                    <button type="button" class="link-button" onClick={() => setCustom(key, stored()?.custom_fields[key] ?? "")}>Keep it</button></p>
                )}
              </For>
              <fieldset class="family-fields">
                <legend><i class="plus icon" aria-hidden="true" />A field of your own</legend>
                <div class="new-field">
                  <div class="field">
                    <label for={id("new-name")}>Name</label>
                    <input id={id("new-name")} type="text" maxLength={80} value={newName()} placeholder="For example: Sequenced by"
                           onInput={(event) => setNewName(event.currentTarget.value)} onKeyDown={addOnEnter} />
                  </div>
                  <div class="field">
                    <label for={id("new-text")}>Text</label>
                    <input id={id("new-text")} type="text" value={newText()}
                           onInput={(event) => setNewText(event.currentTarget.value)} onKeyDown={addOnEnter} />
                  </div>
                  <button type="button" class="ui small button" disabled={!newName().trim() || newProblem() !== null} onClick={addCustom}>Add field</button>
                </div>
                <Show when={newProblem()}>{(why) => <small class="muted" role="status">{why()}</small>}</Show>
              </fieldset>
            </Show>
            <Show when={hasFamily()}>
              <fieldset class="family-fields">
                <legend><i class="sitemap icon" aria-hidden="true" />Family</legend>
                <p class="muted">Who this person is in a family. A cohort's Family tab sets these labels against what the DNA says.</p>
                <div class="details-grid">
                  <div class="field">
                    <label for={id("family_id")}>Family name or code</label>
                    <input id={id("family_id")} type="text" value={value("family_id")} readOnly={props.readOnly}
                           list={id("family_id-options")} placeholder="The same text for everyone in one family"
                           onInput={(event) => set("family_id", event.currentTarget.value)} />
                    <datalist id={id("family_id-options")}><For each={families()}>{(f) => <option value={f} />}</For></datalist>
                  </div>
                  <div class="field">
                    <label for={id("family_role")}>Role in the family</label>
                    <select id={id("family_role")} class="ui dropdown" disabled={props.readOnly} value={value("family_role")}
                            onChange={(event) => set("family_role", event.currentTarget.value)}>
                      <option value="">Not given</option>
                      <For each={roles()}>{(role) => <option value={role.id}>{role.label}</option>}</For>
                      <Show when={value("family_role") && !roles().some((r) => r.id === value("family_role"))}>
                        <option value={value("family_role")}>{value("family_role")}</option>
                      </Show>
                    </select>
                  </div>
                  <For each={["father", "mother"] as const}>
                    {(parent) => (
                      <div class="field">
                        <label for={id(parent)}>{parent === "father" ? "Father, if his genome is here" : "Mother, if her genome is here"}</label>
                        <select id={id(parent)} class="ui dropdown" disabled={props.readOnly} value={value(parent)}
                                onChange={(event) => set(parent, event.currentTarget.value)}>
                          <option value="">Not here or not given</option>
                          <For each={parentChoices()}>{(s) => <option value={s.sample_id}>{sampleName(s)}</option>}</For>
                          <Show when={value(parent) && !parentChoices().some((s) => s.sample_id === value(parent))}>
                            <option value={value(parent)}>{value(parent)} (not on this machine)</option>
                          </Show>
                        </select>
                      </div>
                    )}
                  </For>
                </div>
                <Show when={state() === "failed" && refused()?.parents}>
                  <p class="save-note failed" role="alert"><i class="exclamation triangle icon" aria-hidden="true" />{refused()!.why}</p>
                </Show>
                <div class="field">
                  <label for={id("family_note")}>Family note</label>
                  <input id={id("family_note")} type="text" value={value("family_note")} readOnly={props.readOnly}
                         placeholder="Anything else about how this person is related"
                         onInput={(event) => set("family_note", event.currentTarget.value)} />
                </div>
              </fieldset>
            </Show>
            <div class="field">
              <label for={id("notes")}>Notes</label>
              <textarea id={id("notes")} rows={3} value={value("notes")} readOnly={props.readOnly}
                        onInput={(event) => set("notes", event.currentTarget.value)} />
            </div>
            <Show when={!props.readOnly}>
              <div class="details-actions">
                <button type="submit" class="ui small primary button" disabled={(Object.keys(changed()).length === 0 && !newName().trim()) || newProblem() !== null || state() === "saving"}>
                  Save details
                </button>
                <SaveNote state={state()} reason={refused()?.why} onRetry={() => void save()} />
              </div>
            </Show>
          </form>
        </Show>
      </Show>
    </div>
  );
}

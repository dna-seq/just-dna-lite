import { Show } from "solid-js";
import glyphs from "../../../just-dna-pipelines/src/just_dna_pipelines/annotation/icons/species.json";

// One icon per species, in a disc tinted with the species' own colour (Anton's pick of option B, 2026-12-24, 654772518).
// Icons: Phosphor duotone (MIT, https://phosphoricons.com); mouse and rat share Lucide's `rat` (ISC, https://lucide.dev),
// told apart by colour, as Phosphor has no rodent. Keyed on the API's `species_id` (GET /api/species); a species the
// app does not know gets a neutral disc with a question mark, never the human icon. The drawings are the report's own file, so both show one icon.
type Glyph = { colour: string; name: string; box: string; stroke: boolean; body: string };

const GLYPHS: Record<string, Glyph> = glyphs;

export const speciesColour = (id: string | null | undefined): string => (id && GLYPHS[id]?.colour) || "#8a94a0";

/** The species' icon in its disc; `label` is the text read aloud and shown on hover (the sample's own species text). */
export function SpeciesIcon(props: { id: string | null | undefined; label?: string | null; size?: number }) {
  const glyph = () => (props.id ? GLYPHS[props.id] : undefined);
  const size = () => props.size ?? 28;
  const title = () => props.label || glyph()?.name || "Species not known to the app";
  return (
    <span class="species-icon" role="img" aria-label={title()} title={title()}
          style={{ width: `${size()}px`, height: `${size()}px`, color: speciesColour(props.id),
                   background: `${speciesColour(props.id)}22` }}>
      <Show when={glyph()} fallback={<span class="species-unknown" aria-hidden="true">?</span>}>
        {(g) => (
          <svg xmlns="http://www.w3.org/2000/svg" viewBox={g().box} aria-hidden="true"
               fill={g().stroke ? "none" : "currentColor"} stroke={g().stroke ? "currentColor" : "none"}
               stroke-width={g().stroke ? 2 : undefined} stroke-linecap="round" stroke-linejoin="round"
               innerHTML={g().body} />
        )}
      </Show>
    </span>
  );
}

/** What a module is for: its species' icon and name, and the reference genome its positions are on ("Human · GRCh38";
 * Anton, 2026-12-26: "modules should have an icon of the species"). Nothing from a server that states neither. */
export function ModuleFor(props: { species?: string | null; assembly?: string | null }) {
  const name = () => (props.species ? GLYPHS[props.species]?.name : undefined) ?? "Species not known";
  return (
    <Show when={props.species !== undefined && props.species !== null}>
      <span class="module-for" title={`Made for ${name()} genomes; its positions are on the reference genome ${props.assembly || "it does not state"}`}>
        <SpeciesIcon id={props.species} label={name()} size={20} />{name()}{props.assembly ? ` · ${props.assembly}` : ""}
      </span>
    </Show>
  );
}

import { createMemo, createSignal, For, onCleanup, onMount, Show } from "solid-js";
import type { AncestryModel, PopulationResult } from "../api/client";
import { percent, shortName, type Colours } from "./AncestryTab";

/** The map's own frame: the world from 90° north to 60° south, one unit a degree (`public/world-land.svg`). */
const WORLD = { w: 360, h: 150 };
const NARROWEST = 40;
type View = { x: number; y: number; w: number };
type Place = { id: string; name: string; short: string; x: number; y: number };

/** Keeps a view on the map; `shape` is the frame's height over its width (a phone's is nearly square, so the whole
 * world leaves sea above and below it). */
const clampView = (v: View, shape: number): View => {
  const w = Math.min(WORLD.w, Math.max(NARROWEST, v.w));
  const h = w * shape;
  return { w, x: Math.min(WORLD.w - w, Math.max(0, v.x)), y: h > WORLD.h ? (WORLD.h - h) / 2 : Math.min(WORLD.h - h, Math.max(0, v.y)) };
};

/** A model's groups that have a sampling place; groups given the very same place stand side by side round it. */
export function placesOf(model: AncestryModel): Place[] {
  const at = new Map<string, AncestryModel["groups"]>();
  for (const g of model.groups) {
    if (g.lat == null || g.lon == null) continue;
    const key = `${g.lat},${g.lon}`;
    at.set(key, [...(at.get(key) ?? []), g]);
  }
  return [...at.values()].flatMap((groups) => groups.map((g, i) => {
    const turn = (2 * Math.PI * i) / groups.length;
    const off = groups.length > 1 ? 0.7 : 0;
    return { id: g.id, name: g.name, short: shortName(model, g.id, g.name),
             x: g.lon! + 180 + off * Math.cos(turn), y: 90 - g.lat! + off * Math.sin(turn) };
  }));
}

/** Where the panel's populations were sampled, with one person's nearest ones coloured and sized by probability
 * (Anton, 2026-12-24: "a nice interactive map like ancestry"). Drag to move, the buttons to zoom (the wheel stays the
 * page's own), a dot to read what each person got for it. The colours are the lists' own. */
export function AncestryMap(props: { model: AncestryModel; people: { label: string; result: PopulationResult }[]; colours: Colours }) {
  const [who, setWho] = createSignal(0);
  const [picked, setPicked] = createSignal<string | null>(null);
  const [moved, setMoved] = createSignal<View | null>(null);
  const [px, setPx] = createSignal(800);
  let svg!: SVGSVGElement;
  onMount(() => {
    const seen = new ResizeObserver(() => setPx(svg.clientWidth || 800));
    seen.observe(svg);
    onCleanup(() => seen.disconnect());
  });
  const shape = () => (px() < 500 ? 0.75 : WORLD.h / WORLD.w);
  const places = createMemo(() => placesOf(props.model));
  const person = () => props.people[Math.min(who(), props.people.length - 1)];
  const chance = (p: { result: PopulationResult }, id: string) => p.result.ranked.find((row) => row.label === id)?.probability ?? 0;
  const drawn = createMemo(() => [...places()].sort((a, b) => chance(person(), a.id) - chance(person(), b.id)));
  const unplaced = () => person().result.ranked.filter((row) => !places().some((p) => p.id === row.label));
  /** The view that holds every population listed for this person, with room round it. */
  const fitted = createMemo((): View => {
    const on = places().filter((p) => chance(person(), p.id) > 0);
    if (!on.length) return { x: 0, y: 0, w: WORLD.w };
    const [x0, x1] = [Math.min(...on.map((p) => p.x)), Math.max(...on.map((p) => p.x))];
    const [y0, y1] = [Math.min(...on.map((p) => p.y)), Math.max(...on.map((p) => p.y))];
    const w = Math.min(WORLD.w, Math.max(70, (x1 - x0) * 1.5, ((y1 - y0) * 1.5) / shape()));
    return clampView({ w, x: (x0 + x1 - w) / 2, y: (y0 + y1 - w * shape()) / 2 }, shape());
  });
  const view = () => moved() ?? fitted();
  const height = () => view().w * shape();
  /** Screen pixels in the map's units, so dots and words keep their size at every zoom. */
  const unit = () => view().w / px();
  const zoom = (by: number) => {
    const v = view();
    const w = Math.min(WORLD.w, Math.max(NARROWEST, v.w * by));
    setMoved(clampView({ w, x: v.x + (v.w - w) / 2, y: v.y + ((v.w - w) * shape()) / 2 }, shape()));
  };
  const radius = (p: number) => (p > 0 ? 5 + 11 * Math.sqrt(p) : 2.5) * unit();
  let from: { px: number; py: number; view: View; dragging: boolean } | null = null;
  const down = (e: PointerEvent) => { if (e.button === 0) from = { px: e.clientX, py: e.clientY, view: view(), dragging: false }; };
  const move = (e: PointerEvent) => {
    if (!from) return;
    const [dx, dy] = [e.clientX - from.px, e.clientY - from.py];
    if (!from.dragging && Math.hypot(dx, dy) < 5) return;     // a click on a dot is not a drag
    if (!from.dragging) { from.dragging = true; svg.setPointerCapture(e.pointerId); }
    setMoved(clampView({ ...from.view, x: from.view.x - dx * unit(), y: from.view.y - dy * unit() }, shape()));
  };
  const up = () => { from = null; };
  const topId = () => person().result.ranked.find((row) => places().some((p) => p.id === row.label))?.label;
  const labelled = () => places().filter((p) => p.id === topId() || p.id === picked());
  const pickedPlace = () => places().find((p) => p.id === picked());
  const far = () => person().result.close_to_panel === false;
  return (
    <div class="ancestry-map">
      <div class="ancestry-map-tools">
        <Show when={props.people.length > 1}>
          <div class="ancestry-map-people" role="group" aria-label="Whose populations the map shows">
            <For each={props.people}>
              {(p, i) => <button type="button" class={`ui mini button${who() === i() ? " teal" : ""}`} aria-pressed={who() === i()}
                                 onClick={() => { setWho(i()); setMoved(null); }}>{p.label}</button>}
            </For>
          </div>
        </Show>
        <div class="ancestry-map-zoom">
          <button type="button" class="ui mini icon button" aria-label="Zoom in" title="Zoom in" disabled={view().w <= NARROWEST} onClick={() => zoom(0.6)}><i class="plus icon" aria-hidden="true" /></button>
          <button type="button" class="ui mini icon button" aria-label="Zoom out" title="Zoom out" disabled={view().w >= WORLD.w} onClick={() => zoom(1 / 0.6)}><i class="minus icon" aria-hidden="true" /></button>
          <button type="button" class="ui mini button" disabled={view().w >= WORLD.w} onClick={() => setMoved(clampView({ x: 0, y: 0, w: WORLD.w }, shape()))}>Whole world</button>
          <button type="button" class="ui mini button" disabled={moved() === null} onClick={() => setMoved(null)}>Show the nearest</button>
        </div>
      </div>
      <svg ref={svg} style={{ "aspect-ratio": String(1 / shape()) }} viewBox={`${view().x} ${view().y} ${view().w} ${height()}`} role="group"
           aria-label={`Map of where the panel's populations were sampled, ${person().label}'s nearest ones coloured`}
           onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
        <image href="/world-land.svg" x="0" y="0" width={WORLD.w} height={WORLD.h} />
        <For each={drawn()}>
          {(p) => {
            const c = () => chance(person(), p.id);
            const words = () => `${p.name}${c() > 0 ? `: ${percent(c())}` : ""}`;
            return (
              <g class="ancestry-map-dot" role="button" tabindex={c() > 0 ? 0 : -1} aria-label={words()} aria-pressed={picked() === p.id}
                 onClick={() => setPicked(picked() === p.id ? null : p.id)}
                 onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setPicked(picked() === p.id ? null : p.id); } }}>
                <title>{words()}</title>
                <circle cx={p.x} cy={p.y} r={Math.max(radius(c()), 8 * unit())} fill="transparent" />
                <circle cx={p.x} cy={p.y} r={radius(c())} fill={c() > 0 ? props.colours(p.id) : "#8b979c"} fill-opacity={c() > 0 ? (far() ? 0.55 : 0.85) : 0.6}
                        stroke={picked() === p.id ? "#1b1c1d" : "#fff"} stroke-width={(picked() === p.id ? 2.5 : 1) * unit()} />
              </g>
            );
          }}
        </For>
        <For each={labelled()}>
          {(p) => {
            const right = () => p.x < view().x + view().w * 0.6;
            const gap = () => radius(chance(person(), p.id)) + 4 * unit();
            return <text class="ancestry-map-label" x={right() ? p.x + gap() : p.x - gap()} y={p.y} font-size={String(13 * unit())}
                         stroke-width={3 * unit()} text-anchor={right() ? "start" : "end"} dominant-baseline="central">{p.short}</text>;
          }}
        </For>
      </svg>
      <div class="ancestry-map-picked" aria-live="polite">
        <Show when={pickedPlace()} fallback={<span class="muted">Choose a dot to read what {props.people.length > 1 ? "each person" : "this genome"} got for it.</span>}>
          {(p) => (
            <><strong>{p().name}</strong>{": "}
              <For each={props.people}>
                {(one, i) => <>{i() ? ", " : ""}{props.people.length > 1 ? `${one.label} ` : ""}{chance(one, p().id) > 0 ? percent(chance(one, p().id)) : "not among the nearest"}</>}
              </For>
            </>
          )}
        </Show>
      </div>
      <p class="muted ancestry-map-note">
        <Show when={far()}>{person().label} is not close to any population in the panel, so the coloured dots are only the nearest ones. </Show>
        A dot is where a population's people were sampled, not where this person's ancestors lived. A larger dot is a higher probability; grey dots are the panel's other populations.
        <Show when={unplaced().length}>{" "}Not on the map, because no sampling place is given: {unplaced().map((row) => `${shortName(props.model, row.label, row.name)} (${percent(row.probability)})`).join(", ")}.</Show>
      </p>
    </div>
  );
}

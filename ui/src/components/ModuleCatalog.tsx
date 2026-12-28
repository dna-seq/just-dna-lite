import { batch, createEffect, createResource, createSignal, For, Match, onMount, Show, Switch, untrack } from "solid-js";
import { MissingModules } from "./MissingModules";
import { OwnModule } from "./OwnModule";
import { StorePublish } from "./StorePublish";
import { StoreVersions } from "./StoreVersions";
import { ModuleFor, SpeciesIcon } from "./SpeciesIcon";
import {
  ApiError,
  getStatus,
  installStoreModule,
  listModules,
  listSpecies,
  listStoreModules,
  listStores,
  moduleDownloadUrl,
  removeOwnModule,
  removeStoreModule,
  STORE_GROUPS,
  STORE_SORTS,
  type ModuleStore,
  type ModuleSummary,
  type StoreModule,
} from "../api/client";

/** A card's description, four lines at first; where that cuts it, *Read more* shows the rest (the catalog cut
 * descriptions mid-sentence, with no way to read them whole). */
function CardText(props: { text: string }) {
  const [open, setOpen] = createSignal(false);
  const [cut, setCut] = createSignal(false);
  let el: HTMLParagraphElement | undefined;
  onMount(() => requestAnimationFrame(() => { if (el) setCut(el.scrollHeight > el.clientHeight + 1); }));
  return (
    <>
      <p ref={el} class="store-card-text" classList={{ open: open() }}>{props.text}</p>
      <Show when={cut()}>
        <button type="button" class="link-button store-card-more" aria-expanded={open()} onClick={() => setOpen(!open())}>
          {open() ? "Show less" : "Read more"}
        </button>
      </Show>
    </>
  );
}

const KIND_WORDS: Record<string, string> = {
  weights: "variant effects",
  pharm_variants: "drug response",
  diplotypes: "gene pairs",
  pgs: "polygenic scores",
};

const counted = (n: number, one: string): string => `${n.toLocaleString("en-US")} ${n === 1 ? one : `${one}s`}`;
/** Who made the module where that is not the namespace itself, its size, and how often it was downloaded: only what the store states. */
const facts = (m: StoreModule): string => [
  m.owner && m.owner !== m.namespace ? `by ${m.owner}` : "",
  m.variant_count ? counted(m.variant_count, "variant") : "",
  m.gene_count ? counted(m.gene_count, "gene") : "",
  m.downloads ? counted(m.downloads, "download") : "",
].filter(Boolean).join(" · ");

const PER_PAGE = 50;
const HUMAN = "homo_sapiens";
const dayFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const day = (iso: string | null | undefined): string => (iso ? dayFormat.format(new Date(iso)) : "");

/** The Module Catalog page (Anton, 2026-12-22: "why I cannot install any modules and see which installed. In the old
 * ui I had installation and removal"): the modules of the chosen store, each saying what is installed here, with
 * Install, Update and Remove (`/api/store/...`), and under them every module this machine can run, whatever its
 * source (`GET /api/modules`). A public demo shows the store without the buttons. */
export default function ModuleCatalog() {
  const [status] = createResource(getStatus);
  const [stores] = createResource(listStores);
  const [store, setStore] = createSignal<string | null>(null);
  const [query, setQuery] = createSignal("");
  const [applied, setApplied] = createSignal("");
  const [page, setPage] = createSignal(1);
  // The species the Catalog is narrowed to, then the reference genome, both kept in the address so a link opens the
  // same view. Human unless another is chosen (`?species=all` for every one; Anton, 2026-12-26: "showing all genomes
  // together for modules might confuse the users and by default we show human").
  const inAddress = new URLSearchParams(window.location.search);
  const [species, setSpeciesSignal] = createSignal<string | null>(inAddress.get("species") === "all" ? null : inAddress.get("species") || HUMAN);
  const [assembly, setAssemblySignal] = createSignal(inAddress.get("assembly") ?? "");
  const [speciesList] = createResource(listSpecies);
  const knownSpecies = () => (speciesList.error ? [] : (speciesList() ?? []));
  const setSpecies = (id: string | null) => {
    batch(() => { setSpeciesSignal(id); setAssemblySignal(""); setPage(1); });
    const address = new URL(window.location.href);
    if (id === HUMAN) address.searchParams.delete("species"); else address.searchParams.set("species", id ?? "all");
    address.searchParams.delete("assembly");
    window.history.replaceState(null, "", address);
  };
  const assemblies = () => knownSpecies().find((s) => s.id === species())?.assemblies ?? [];
  const forWhom = () => `${(speciesName() ?? "").toLowerCase()} genomes${assembly() ? ` on ${assembly()}` : ""}`;
  const speciesName = () => knownSpecies().find((s) => s.id === species())?.common_name ?? species();
  // The store's own three choices (the old Catalog's Show, Namespace and order), kept in the address like the species.
  const fromAddress = (key: string) => new URLSearchParams(window.location.search).get(key) ?? "";
  const [group, setGroupSignal] = createSignal(fromAddress("group"));
  const [namespace, setNamespaceSignal] = createSignal(fromAddress("namespace"));
  const [sort, setSortSignal] = createSignal(fromAddress("sort") || "name");
  const choose = (key: string, set: (value: string) => void, unset = "") => (value: string) => {
    set(value);
    setPage(1);
    const address = new URL(window.location.href);
    if (value && value !== unset) address.searchParams.set(key, value); else address.searchParams.delete(key);
    window.history.replaceState(null, "", address);
  };
  const setAssembly = choose("assembly", setAssemblySignal);
  const setGroup = choose("group", setGroupSignal);
  const setNamespace = choose("namespace", setNamespaceSignal);
  const setSort = choose("sort", setSortSignal, "name");
  const narrowed = () => group() !== "" || namespace() !== "" || applied() !== "";
  const [listing, { refetch }] = createResource(
    () => ({ store: store(), query: applied(), page: page(), species: species(), assembly: assembly(), group: group(), namespace: namespace(), sort: sort() }),
    (ask) => listStoreModules(ask.store, ask.query, ask.page, PER_PAGE, ask.species, { assembly: ask.assembly, group: ask.group, namespace: ask.namespace, sort: ask.sort }),
  );
  // The namespaces seen so far in this store, the chosen one included: the store has no list of them to ask for.
  const [seenNamespaces, setSeenNamespaces] = createSignal<readonly string[]>([]);
  createEffect(() => {
    const items = listing.error ? [] : (listing.latest?.items ?? []);
    const all = new Set([...untrack(seenNamespaces), ...items.map((m) => m.namespace), ...(namespace() ? [namespace()] : [])]);
    if (all.size !== untrack(seenNamespaces).length) setSeenNamespaces([...all].sort((a, b) => a.localeCompare(b)));
  });
  const [installed, { refetch: refetchInstalled }] = createResource(() => species() ?? "", (id, info: { refetching: unknown }) => listModules(id || null, info.refetching === "disk"));
  const [adding, setAdding] = createSignal(false);
  const [publishing, setPublishing] = createSignal(false);
  const removeOwn = async (m: ModuleSummary) => {
    if (!window.confirm(`Remove ${m.title ?? m.name} from this machine? Reports written with it stay, but the module itself is deleted.`)) return;
    setBusy(m.name);
    setNote(null);
    try {
      await removeOwnModule(m.name);
      setNote({ kind: "positive", text: `Removed ${m.title ?? m.name}.` });
      await refetchInstalled("disk");
    } catch (problem) {
      setNote({ kind: "negative", text: `${m.title ?? m.name} was not removed: ${(problem as Error).message}` });
    } finally {
      setBusy(null);
    }
  };
  /** The module whose versions are open under its card. */
  const [versionsOf, setVersionsOf] = createSignal<string | null>(null);
  const [busy, setBusy] = createSignal<string | null>(null);
  // Modules whose logo did not load: they show their icon instead of a broken picture.
  const [noLogo, setNoLogo] = createSignal<ReadonlySet<string>>(new Set());
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  // A resource that failed throws when read, so every read of the two lists goes through these.
  const storePage = () => (listing.error ? undefined : listing.latest);
  const storeList = (): ModuleStore[] => (stores.error ? [] : (stores() ?? []));
  const onMachine = () => (installed.error ? undefined : installed.latest?.filter((m) => !assembly() || m.assembly === assembly()));
  const readOnly = () => !status.error && status()?.immutable_mode === true;
  const label = (m: StoreModule) => m.title ?? m.name;
  const pages = () => Math.max(1, Math.ceil((storePage()?.total ?? 0) / PER_PAGE));
  /** Counts the installs and removals made on the cards, so the notice of missing modules is read again after each. */
  const [changes, setChanges] = createSignal(0);
  const act = async (m: StoreModule, what: "install" | "update" | "remove", version?: string) => {
    if (what === "remove" && !window.confirm(`Remove ${label(m)} from this machine? Reports written with it stay.${m.is_default ? " It is a default module: it will not be installed again by itself." : ""}`)) return;
    setBusy(m.local_key);
    setNote(null);
    try {
      if (what === "remove") {
        await removeStoreModule(m);
        setNote({ kind: "positive", text: `Removed ${label(m)}.` });
      } else {
        const done = await installStoreModule(m, store(), version);
        setNote({ kind: "positive", text: done.passed_over
          ? `This app is older than the module store: ${label(m)} ${done.version} installed, ${done.passed_over} needs a newer version of just-dna-lite.`
          : `${what === "update" ? "Updated" : "Installed"} ${label(m)} ${done.version}.` });
      }
      setChanges(changes() + 1);
      await Promise.all([refetch(), refetchInstalled()]);
    } catch (problem) {
      const reason = problem instanceof ApiError ? problem.message : String((problem as Error).message);
      setNote({ kind: "negative", text: `${label(m)} was not ${what === "remove" ? "removed" : what === "update" ? "updated" : "installed"}: ${reason}` });
    } finally {
      setBusy(null);
    }
  };
  return (
    <div class="app-shell">
      <aside class="sidebar catalog-sidebar" aria-label="Store and installed modules">
        <Show when={storeList().length > 1}>
          <label class="catalog-store user-choice">
            Store
            <select aria-label="Module store" value={store() ?? storeList().find((s) => s.default)?.key ?? ""}
                    onChange={(event) => { setStore(event.currentTarget.value); setSeenNamespaces([]); setNamespace(""); }}>
              <For each={storeList()}>{(s) => <option value={s.key}>{s.label}</option>}</For>
            </select>
          </label>
        </Show>
        <Show when={knownSpecies().length > 0}>
          <label class="catalog-store user-choice">
            Species
            <select aria-label="Species the modules are for" value={species() ?? ""}
                    onChange={(event) => setSpecies(event.currentTarget.value || null)}>
              <For each={knownSpecies()}>{(s) => <option value={s.id} selected={s.id === species()}>{s.common_name} ({s.scientific_name})</option>}</For>
              <option value="" selected={species() === null}>every species</option>
            </select>
            <Show when={species()}>{(id) => <SpeciesIcon id={id()} label={speciesName()} size={26} />}</Show>
          </label>
          <Show when={species() !== null}>
            <label class="catalog-store user-choice">
              Reference genome
              <select aria-label="Reference genome of the modules" value={assembly()} onChange={(event) => setAssembly(event.currentTarget.value)}>
                <option value="">every one</option>
                <For each={assemblies()}>{(name) => <option value={name} selected={name === assembly()}>{name}</option>}</For>
              </select>
            </label>
          </Show>
        </Show>
        <label class="catalog-store user-choice">
          Show
          <select aria-label="Which of the store's modules to show" value={group()} onChange={(event) => setGroup(event.currentTarget.value)}>
            <For each={STORE_GROUPS}>{([value, words]) => <option value={value}>{words}</option>}</For>
          </select>
        </label>
        <label class="catalog-store user-choice">
          Namespace
          <select aria-label="Namespace of the modules" value={namespace()} onChange={(event) => setNamespace(event.currentTarget.value)}>
            <option value="">every namespace</option>
            <For each={seenNamespaces()}>{(ns) => <option value={ns} selected={ns === namespace()}>{ns}</option>}</For>
          </select>
        </label>
        <label class="catalog-store user-choice">
          Order
          <select aria-label="Order of the store's modules" value={sort()} onChange={(event) => setSort(event.currentTarget.value)}>
            <For each={STORE_SORTS}>{([value, words]) => <option value={value}>{words}</option>}</For>
          </select>
        </label>
        <form class="ui fluid action input catalog-search" onSubmit={(event) => { event.preventDefault(); setApplied(query().trim()); setPage(1); }}>
          <input type="search" placeholder="Search the store by name or description" aria-label="Search the store" value={query()}
                 onInput={(event) => setQuery(event.currentTarget.value)} />
          <button type="submit" class="ui teal button"><i class="search icon" aria-hidden="true" />Search</button>
        </form>
        <div class="list-heading">On this machine <Show when={onMachine()}>{(list) => <span class="ui mini circular label">{list().length}</span>}</Show></div>
        <Show when={!readOnly()}>
          <button type="button" class="ui fluid basic teal button" aria-expanded={adding()} onClick={() => { setAdding(true); window.scrollTo({ top: 0 }); }}>
            <i class="plus icon" aria-hidden="true" />Add your own module
          </button>
          <button type="button" class="ui fluid basic teal button" aria-expanded={publishing()} onClick={() => { setPublishing(true); window.scrollTo({ top: 0 }); }}>
            <i class="cloud upload icon" aria-hidden="true" />Publish a module
          </button>
        </Show>
        <Switch>
          <Match when={installed.error}>
            <div class="ui negative message">The modules could not be read: {String(installed.error?.message)}</div>
          </Match>
          <Match when={onMachine() === undefined}>
            <p class="muted"><i class="notched circle loading icon" />Reading the modules…</p>
          </Match>
          <Match when={onMachine()}>
            {(list) => (
              <Show when={list().length > 0} fallback={<p class="muted">{species() ? `No module on this machine is for ${forWhom()}.` : "No module on this machine yet."}</p>}>
              <ul class="installed-list">
                <For each={[...list()].sort((a: ModuleSummary, b: ModuleSummary) => (a.title ?? a.name).localeCompare(b.title ?? b.name))}>
                  {(m) => (
                    <li title={m.name}>
                      <span class="installed-name"><i class={`${m.icon ?? "dna"} icon`} style={{ color: m.color ?? undefined }} aria-hidden="true" />{m.title ?? m.name}</span>
                      <small class="muted">{m.version ?? "version not stated"} · {KIND_WORDS[m.lead_table] ?? m.lead_table}</small>
                      <ModuleFor species={m.species} assembly={m.assembly} />
                      <a href={moduleDownloadUrl(m.name)} download="" aria-label={`Download ${m.title ?? m.name} as a zip`}>Download</a>
                      <Show when={m.trial_install && !readOnly()}>
                        <button type="button" class="link-button" disabled={busy() !== null} aria-label={`Remove ${m.title ?? m.name}`} onClick={() => void removeOwn(m)}>Remove</button>
                      </Show>
                    </li>
                  )}
                </For>
              </ul>
              </Show>
            )}
          </Match>
        </Switch>
      </aside>
      <div class="main-area">
        <MissingModules changes={changes()} onInstalled={() => { void refetch(); void refetchInstalled("disk"); }} />
        <section class="view">
          <div class="banner">
            <i class="book icon" aria-hidden="true" />
            <span>Module Catalog <Show when={storePage()}>{(l) => <Show when={pages() === 1 || !l().filtered_out}><strong>{l().total - (l().filtered_out ?? 0)}</strong></Show>}</Show></span>
            <span class="spacer" />
            <Show when={storePage()}>{(l) => <span class="catalog-url">{l().url}</span>}</Show>
          </div>
          <div class="catalog-body">
            <Show when={publishing()}><StorePublish store={store()} onPublished={() => void refetch()} onClose={() => setPublishing(false)} /></Show>
            <Show when={adding()}><OwnModule onAdded={() => void refetchInstalled("disk")} onClose={() => setAdding(false)} /></Show>
            <Show when={note()}>{(n) => <div class={`ui ${n().kind} message`}>{n().text}</div>}</Show>
        <Switch>
          <Match when={listing.error}>
            <div class="ui negative message">
              The store could not be read: {String(listing.error?.message)}. The modules already on this machine are listed in the left panel.
            </div>
          </Match>
          <Match when={storePage() === undefined}>
            <p class="muted"><i class="notched circle loading icon" />Reading the store…</p>
          </Match>
          <Match when={storePage()?.items.length === 0}>
            <p class="muted">
              <Show when={species()} fallback={<>No module in this store matches what is chosen in the left panel<Show when={applied()}> and “{applied()}”</Show>.<Show when={narrowed()}> <button type="button" class="link-button" onClick={() => { setGroup(""); setNamespace(""); setQuery(""); setApplied(""); }}>Show all modules</button></Show></>}>
                No module in this store <Show when={narrowed()} fallback={<>is for {forWhom()} yet.</>}>for {forWhom()} matches what is chosen in the left panel<Show when={applied()}> and “{applied()}”</Show>.</Show>
                <Show when={species() === HUMAN && assembly() && assembly() !== "GRCh38"}> A human file on GRCh37 is converted to GRCh38 when it is read, so the GRCh38 modules are the ones for it.</Show>
                {" "}<button type="button" class="link-button" onClick={() => { setSpecies(HUMAN); setGroup(""); setNamespace(""); setQuery(""); setApplied(""); }}>Show all human modules</button>
              </Show>
            </p>
          </Match>
          <Match when={storePage()}>
            {(l) => (
              <>
                <div class="store-cards">
                  <For each={l().items}>
                    {(m) => {
                      const outdated = () => m.installed_version !== null && m.latest_version !== null && m.installed_version !== m.latest_version
                        && m.newer_needs_newer_app !== m.latest_version;
                      return (
                        <div class="store-card" classList={{ installed: m.installed_version !== null }}>
                          <div class="store-card-top">
                            <Show when={m.logo_url && !noLogo().has(m.local_key)} fallback={<i class={`large ${m.icon ?? "dna"} icon`} style={{ color: m.color ?? "#00b5ad" }} aria-hidden="true" />}>
                              <img src={m.logo_url ?? ""} alt="" loading="lazy"
                                   onError={() => setNoLogo(new Set([...noLogo(), m.local_key]))} />
                            </Show>
                            <div class="store-card-name">
                              <b>{label(m)}</b>
                              <small class="muted">{m.namespace}/{m.name}</small>
                            </div>
                          </div>
                          <ModuleFor species={m.species} assembly={m.assembly} />
                          <CardText text={m.description ?? "No description."} />
                          <Show when={m.first_released || m.last_updated || m.license}>
                            <small class="muted store-card-dates">
                              <Show when={m.first_released}>First released {day(m.first_released)}</Show>
                              <Show when={m.first_released && m.last_updated}> · </Show>
                              <Show when={m.last_updated}>updated {day(m.last_updated)}</Show>
                              <Show when={m.license}> · {m.license}</Show>
                            </small>
                          </Show>
                          <Show when={facts(m)}>{(text) => <small class="muted store-card-facts">{text()}</small>}</Show>
                          <div class="store-card-foot">
                            <span class="ui mini basic label">latest {m.latest_version ?? "not stated"}</span>
                            <Show when={m.installed_version}>
                              <span class={`ui mini ${outdated() ? "orange" : "green"} label`}>installed {m.installed_version}</span>
                            </Show>
                            <Show when={m.installed_version !== null && m.newer_needs_newer_app}>
                              <span class="ui mini basic label" title="This app is older than the module store and cannot read that version; a newer just-dna-lite can.">
                                {m.newer_needs_newer_app} needs a newer app
                              </span>
                            </Show>
                            <Show when={m.is_default}><span class="ui mini basic teal label">default</span></Show>
                            <span class="spacer" />
                            <Show when={!readOnly()}>
                              <Show when={m.installed_version === null}>
                                <button type="button" class="ui mini teal button" classList={{ loading: busy() === m.local_key }}
                                        disabled={busy() !== null} onClick={() => void act(m, "install")}>
                                  <i class="download icon" aria-hidden="true" />Install
                                </button>
                              </Show>
                              <Show when={outdated()}>
                                <button type="button" class="ui mini orange button" classList={{ loading: busy() === m.local_key }}
                                        disabled={busy() !== null} onClick={() => void act(m, "update")}>
                                  <i class="arrow up icon" aria-hidden="true" />Update to {m.latest_version}
                                </button>
                              </Show>
                              <Show when={m.installed_version !== null}>
                                <button type="button" class="ui mini basic button" disabled={busy() !== null} onClick={() => void act(m, "remove")}>
                                  <i class="trash alternate outline icon" aria-hidden="true" />Remove
                                </button>
                              </Show>
                            </Show>
                          </div>
                          <button type="button" class="link-button store-card-more" aria-expanded={versionsOf() === m.local_key}
                                  onClick={() => setVersionsOf(versionsOf() === m.local_key ? null : m.local_key)}>
                            {versionsOf() === m.local_key ? "Hide versions" : "All versions"}
                          </button>
                          <Show when={versionsOf() === m.local_key}>
                            <StoreVersions module={m} store={store()} busy={busy() !== null} readOnly={readOnly()}
                                           onInstall={(version) => void act(m, "install", version)} />
                          </Show>
                        </div>
                      );
                    }}
                  </For>
                </div>
                <Show when={pages() > 1}>
                  <div class="catalog-pages">
                    <button type="button" class="ui mini basic button" disabled={page() <= 1} onClick={() => setPage(page() - 1)}>Previous</button>
                    <span class="muted">Page {page()} of {pages()}</span>
                    <button type="button" class="ui mini basic button" disabled={page() >= pages()} onClick={() => setPage(page() + 1)}>Next</button>
                  </div>
                </Show>
              </>
            )}
          </Match>
        </Switch>
          </div>
        </section>
      </div>
    </div>
  );
}

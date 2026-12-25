import { createEffect, createResource, createSignal, For, on, Show } from "solid-js";
import {
  changePublishedVersion, listPublished, listPublishedVersions, replacePublishedLogo, type PublishedVersion, type StoreAccount,
} from "../api/client";

const words = (problem: unknown): string => (problem instanceof Error ? problem.message : String(problem));

/** What the signed-in account has published: withdraw a version or bring it back, change its release notes and logo
 * (the old Catalog's *Yank* and metadata forms). The module's data can never be changed here. */
export function StorePublished(props: { store: StoreAccount; onChanged: () => void }) {
  const [namespace, setNamespace] = createSignal(props.store.namespaces[0] ?? "");
  const [module, setModule] = createSignal("");
  const [modules] = createResource(() => (namespace() ? { key: props.store.key, namespace: namespace() } : null), (ask) => listPublished(ask.key, ask.namespace));
  const [versions, { refetch }] = createResource(
    () => (namespace() && module() ? { key: props.store.key, namespace: namespace(), module: module() } : null),
    (ask) => listPublishedVersions(ask.key, ask.namespace, ask.module));
  const [open, setOpen] = createSignal<{ version: string; what: "withdraw" | "notes" } | null>(null);
  const [notes, setNotes] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  createEffect(on([namespace, module], () => { setOpen(null); setNote(null); }, { defer: true }));
  const act = async (work: () => Promise<{ message: string }>) => {
    setBusy(true);
    setNote(null);
    try {
      setNote({ kind: "positive", text: (await work()).message });
      setOpen(null);
      await refetch();
      props.onChanged();
    } catch (problem) {
      setNote({ kind: "negative", text: words(problem) });
    } finally {
      setBusy(false);
    }
  };
  const change = (v: PublishedVersion, body: { withdrawn: boolean } | { notes: string }) =>
    act(() => changePublishedVersion(props.store.key, namespace(), module(), v.version, body));
  const isOpen = (v: PublishedVersion, what: "withdraw" | "notes") => open()?.version === v.version && open()?.what === what;
  return (
    <section class="store-published" aria-label="Modules you have published">
      <h4>Modules you have published</h4>
      <div class="ui form">
        <Show when={props.store.namespaces.length > 1}>
          <div class="field">
            <label for="published-namespace">Namespace</label>
            <select id="published-namespace" value={namespace()} disabled={busy()} onChange={(event) => { setModule(""); setNamespace(event.currentTarget.value); }}>
              <For each={props.store.namespaces}>{(ns) => <option value={ns}>{ns}</option>}</For>
            </select>
          </div>
        </Show>
        <Show when={!modules.error} fallback={<div class="ui negative message visible">{words(modules.error)}</div>}>
          <Show when={(modules() ?? []).length > 0} fallback={<p class="muted">{modules.loading ? "Asking the store…" : `The store lists no module in ${namespace()}.`}</p>}>
            <div class="field">
              <label for="published-module">Published module</label>
              <select id="published-module" value={module()} disabled={busy()} onChange={(event) => setModule(event.currentTarget.value)}>
                <option value="">Choose one to see its versions</option>
                <For each={modules()}>{(m) => <option value={m.name}>{m.title ? `${m.title} (${m.name})` : m.name}</option>}</For>
              </select>
            </div>
          </Show>
        </Show>
      </div>
      <Show when={versions.error}><div class="ui negative message visible">{words(versions.error)}</div></Show>
      <ul class="published-versions">
        <For each={versions.error || !module() ? [] : (versions.latest ?? [])}>
          {(v) => (
            <li>
              <div class="published-line">
                <b>{v.version}</b>
                <Show when={v.withdrawn}><span class="ui small orange label">withdrawn</span></Show>
                <small class="muted">
                  {v.published ? `published ${new Date(v.published).toLocaleDateString()}, ` : ""}{v.downloads === 1 ? "1 download" : `${v.downloads} downloads`}
                </small>
                <span class="published-actions">
                  <button type="button" class="ui mini basic button" disabled={busy()} onClick={() => { setNotes(v.notes); setNote(null); setOpen({ version: v.version, what: "notes" }); }}>Edit notes</button>
                  <label class="ui mini basic button" classList={{ disabled: busy() }}>
                    Change logo
                    <input type="file" accept="image/png,image/jpeg" disabled={busy()} aria-label={`New logo for version ${v.version}`} onChange={(event) => {
                      const file = event.currentTarget.files?.[0];
                      event.currentTarget.value = "";
                      if (file) void act(() => replacePublishedLogo(props.store.key, namespace(), module(), v.version, file));
                    }} />
                  </label>
                  <Show when={v.withdrawn} fallback={
                    <button type="button" class="ui mini basic red button" disabled={busy()} onClick={() => { setNote(null); setOpen({ version: v.version, what: "withdraw" }); }}>Withdraw…</button>
                  }>
                    <button type="button" class="ui mini basic button" disabled={busy()} onClick={() => void change(v, { withdrawn: false })}>Bring back</button>
                  </Show>
                </span>
              </div>
              <Show when={isOpen(v, "notes")} fallback={<Show when={v.notes}><p class="published-notes">{v.notes}</p></Show>}>
                <div class="ui form">
                  <textarea rows={4} maxLength={4000} aria-label={`Release notes of version ${v.version}`} value={notes()} disabled={busy()} onInput={(event) => setNotes(event.currentTarget.value)} />
                  <button type="button" class="ui small teal button" disabled={busy() || notes().trim() === "" || notes().trim() === v.notes} onClick={() => void change(v, { notes: notes().trim() })}>Save notes</button>
                  <button type="button" class="ui small basic button" disabled={busy()} onClick={() => setOpen(null)}>Cancel</button>
                </div>
              </Show>
              <Show when={isOpen(v, "withdraw")}>
                <div class="ui warning message visible publish-question" role="alert">
                  Withdraw version <b>{v.version}</b> of <b>{namespace()}/{module()}</b> from {props.store.label}? The store stops offering it to
                  everyone. Copies already installed keep working, and you can bring it back.
                  <br />
                  <button type="button" class="ui orange button" disabled={busy()} onClick={() => void change(v, { withdrawn: true })}>Yes, withdraw it</button>
                  <button type="button" class="ui basic button" disabled={busy()} onClick={() => setOpen(null)}>Not now</button>
                </div>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <Show when={note()}>{(n) => <div class={`ui ${n().kind} message visible`} role="status">{n().text}</div>}</Show>
    </section>
  );
}

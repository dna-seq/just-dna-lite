import { createEffect, createResource, createSignal, For, on, Show } from "solid-js";
import {
  checkBeforePublishing, claimNamespace, createStoreAccount, forgetStoreToken, listPublishable, listStoreAccounts, publishModule, saveStoreToken,
  type PublishCheck,
} from "../api/client";
import { StorePublished } from "./StorePublished";

const words = (problem: unknown): string => (problem instanceof Error ? problem.message : String(problem));

/** Publish a module to the store chosen in the left panel (the old Catalog's account and Publish panes, on
 * `/api/registry/...`): sign in with the store's token, choose a module and a namespace, ask the store whether it
 * would accept it, publish. A publish is asked about once more, naming the store and what cannot be undone. The
 * token goes in and never comes back. */
export function StorePublish(props: { store: string | null; onPublished: () => void; onClose: () => void }) {
  const [accounts, { refetch }] = createResource(listStoreAccounts);
  const [modules] = createResource(listPublishable);
  const [token, setToken] = createSignal("");
  const [module, setModule] = createSignal("");
  const [namespace, setNamespace] = createSignal("");
  const [changes, setChanges] = createSignal("");
  const [person, setPerson] = createSignal("");
  const [claiming, setClaiming] = createSignal<string | null>(null);
  const [busy, setBusy] = createSignal<"token" | "account" | "namespace" | "check" | "publish" | null>(null);
  const [published, setPublished] = createSignal(0);
  const [asking, setAsking] = createSignal(false);
  const [checked, setChecked] = createSignal<PublishCheck | null>(null);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative" | "warning"; text: string } | null>(null);
  const store = () => {
    const all = accounts.error ? undefined : accounts.latest;
    return all?.stores.find((s) => s.key === (props.store ?? all.selected));
  };
  const sendable = () => (modules.error ? [] : (modules() ?? [])).filter((m) => m.has_spec);
  const chosen = () => sendable().find((m) => m.name === module());
  const target = () => (store()?.namespaces.includes(namespace()) ? namespace() : (store()?.namespaces[0] ?? namespace().trim()));
  const ref = () => `${target()}/${chosen()?.catalog_name}@${chosen()?.version}`;
  const ready = () => chosen() !== undefined && target() !== "" && busy() === null;
  // An answer is about one store, module and namespace: a change of any drops it, and a question left open.
  const forget = () => { setAsking(false); setChecked(null); setNote(null); };
  createEffect(on(() => props.store, () => { forget(); setToken(""); setNamespace(""); setClaiming(null); }, { defer: true }));
  const run = async (what: "token" | "account" | "namespace" | "check" | "publish", work: () => Promise<void>) => {
    forget();
    setBusy(what);
    try {
      await work();
    } catch (problem) {
      setNote({ kind: "negative", text: words(problem) });
    } finally {
      setBusy(null);
    }
  };
  const signIn = (key: string) => run("token", async () => {
    const saved = await saveStoreToken(key, token().trim());
    setToken("");
    setNote({ kind: saved.verified ? "positive" : "warning", text: saved.message });
    await refetch();
  });
  const makeAccount = (key: string) => run("account", async () => {
    const made = await createStoreAccount(key, person().trim());
    setPerson("");
    setNote({ kind: "positive", text: made.message });
    await refetch();
  });
  const claim = (key: string) => run("namespace", async () => {
    const name = (claiming() ?? "").trim().toLowerCase();
    const made = await claimNamespace(key, name);
    setClaiming(null);
    await refetch();
    setNamespace(name);
    setNote({ kind: "positive", text: made.message });
  });
  const signOut = (key: string, label: string) => run("token", async () => {
    await forgetStoreToken(key);
    setNote({ kind: "positive", text: `Signed out of ${label}: its token is removed from this machine. It still works at the store until you revoke it there.` });
    await refetch();
  });
  return (
    <section class="own-module store-publish" aria-label="Publish a module">
      <div class="own-module-head">
        <h3><i class="cloud upload icon" aria-hidden="true" />Publish a module</h3>
        <button type="button" class="ui mini basic button" disabled={busy() === "publish"} onClick={() => props.onClose()}>Close</button>
      </div>
      <Show when={accounts.error}><div class="ui negative message">The stores could not be read: {words(accounts.error)}</div></Show>
      <Show when={store()}>
        {(s) => (
          <>
            <p>
              Store: <b>{s().label}</b> <small class="muted">{s().url}</small>.{" "}
              {s().mode === "test" ? "A testing ground: publish here first to rehearse." : "The public catalog: what you publish is visible to everyone."}
              {" "}The store is chosen in the left panel.
            </p>
            <Show when={s().token_set} fallback={<>
              <form class="ui form" onSubmit={(event) => { event.preventDefault(); void signIn(s().key); }}>
                <div class="field">
                  <label for="store-token">Token for {s().label}</label>
                  <input id="store-token" type="password" autocomplete="off" value={token()} disabled={busy() !== null}
                         onInput={(event) => setToken(event.currentTarget.value)} />
                  <small class="muted">Kept on this machine for this store only, and never shown again.</small>
                </div>
                <button type="submit" class="ui teal button" classList={{ loading: busy() === "token" }} disabled={busy() !== null || token().trim() === ""}>Sign in</button>
              </form>
              <form class="ui form new-account" onSubmit={(event) => { event.preventDefault(); void makeAccount(s().key); }}>
                <h4>No account yet?</h4>
                <div class="field">
                  <label for="store-person">Your name at {s().label}</label>
                  <input id="store-person" type="text" autocomplete="off" maxLength={32} value={person()} disabled={busy() !== null}
                         onInput={(event) => setPerson(event.currentTarget.value)} />
                  <small class="muted">
                    2 to 32 letters, digits or _. Everyone can see the account name made from it. No email is asked for. If this machine
                    had an account here before, you get that one back.
                  </small>
                </div>
                <button type="submit" class="ui basic teal button" classList={{ loading: busy() === "account" }} disabled={busy() !== null || !/^[A-Za-z0-9_]{2,32}$/.test(person().trim())}>Create an account</button>
              </form>
            </>}>
              <div class="account-line">
                <i class="user circle icon" aria-hidden="true" />
                <span>{s().account ? <>Signed in as <b>{s().display_name || s().account}</b></> : "A token is saved; the store has not said whose it is"}</span>
                <button type="button" class="ui mini basic button" disabled={busy() !== null} onClick={() => void signOut(s().key, s().label)}>Sign out</button>
              </div>
              <div class="ui form">
                <div class="field">
                  <label for="publish-module">Module</label>
                  <select id="publish-module" value={module()} disabled={busy() !== null} onChange={(event) => { forget(); setModule(event.currentTarget.value); }}>
                    <option value="">Choose a module on this machine</option>
                    <For each={sendable()}>{(m) => <option value={m.name} disabled={!m.version}>{m.title} ({m.name}, {m.version || "no version stated"})</option>}</For>
                  </select>
                  <small class="muted">
                    <Show when={!modules.error} fallback={`The modules could not be read: ${words(modules.error)}`}>Only modules with their source files are listed; the store builds from those.</Show>
                  </small>
                </div>
                <div class="field">
                  <label for="publish-namespace">Namespace</label>
                  <Show when={s().namespaces.length > 0} fallback={
                    <p id="publish-namespace" class="muted">Your account has no namespace yet. Modules are published under one, as namespace/module.</p>
                  }>
                    <select id="publish-namespace" value={target()} disabled={busy() !== null} onChange={(event) => { forget(); setNamespace(event.currentTarget.value); }}>
                      <For each={s().namespaces}>{(ns) => <option value={ns}>{ns}</option>}</For>
                    </select>
                  </Show>
                  <Show when={claiming() !== null} fallback={
                    <button type="button" class="ui mini basic button new-namespace" disabled={busy() !== null} onClick={() => { forget(); setClaiming(""); }}>New namespace</button>
                  }>
                    <div class="claim-line">
                      <input type="text" aria-label="Name of the new namespace" placeholder="small letters, digits, hyphens" maxLength={100} value={claiming() ?? ""} disabled={busy() !== null}
                             onInput={(event) => setClaiming(event.currentTarget.value)}
                             onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); if ((claiming() ?? "").trim()) void claim(s().key); } }} />
                      <button type="button" class="ui small teal button" classList={{ loading: busy() === "namespace" }} disabled={busy() !== null || (claiming() ?? "").trim() === ""} onClick={() => void claim(s().key)}>Claim it</button>
                      <button type="button" class="ui small basic button" disabled={busy() !== null} onClick={() => setClaiming(null)}>Cancel</button>
                    </div>
                    <small class="muted">It is public, and it stays with your account.</small>
                  </Show>
                </div>
                <div class="field">
                  <label for="publish-changes">What changed (optional)</label>
                  <textarea id="publish-changes" rows={2} maxLength={4000} value={changes()} disabled={busy() !== null} onInput={(event) => setChanges(event.currentTarget.value)} />
                </div>
                <button type="button" class="ui basic teal button" classList={{ loading: busy() === "check" }} disabled={!ready()}
                        onClick={() => void run("check", async () => { setChecked(await checkBeforePublishing(s().key, module(), target())); })}>
                  <i class="clipboard check icon" aria-hidden="true" />Ask the store to check it
                </button>
                <button type="button" class="ui teal button" classList={{ loading: busy() === "publish" }} disabled={!ready() || asking()}
                        onClick={() => { setNote(null); setAsking(true); }}>
                  <i class="cloud upload icon" aria-hidden="true" />Publish…
                </button>
              </div>
              <Show when={busy() === "check" || busy() === "publish"}>
                <p role="status">{busy() === "check" ? "The store is checking the module" : "Publishing: the store is building the module"}. A large one takes several minutes; keep this page open.</p>
              </Show>
            </Show>
            <Show when={checked()}>
              {(c) => (
                <div class={`ui ${c().would_publish ? (c().scope === "full" ? "positive" : "warning") : "negative"} message visible publish-check`} role="status">
                  {c().message}
                  <Show when={c().errors.length > 0}><ul class="own-module-findings"><For each={c().errors}>{(text) => <li>{text}</li>}</For></ul></Show>
                  <Show when={c().warnings.length > 0}>
                    <details class="own-module-warnings">
                      <summary>{c().warnings.length === 1 ? "1 warning" : `${c().warnings.length} warnings`} from the store</summary>
                      <ul class="own-module-findings"><For each={c().warnings}>{(text) => <li>{text}</li>}</For></ul>
                    </details>
                  </Show>
                </div>
              )}
            </Show>
            <Show when={asking() && chosen()}>
              <div class="ui warning message visible publish-question" role="alert">
                Publish <b>{ref()}</b> to <b>{s().label}</b>?{" "}
                {s().mode === "test" ? "This is the testing ground." : "Everyone will see it, and a published version can never be changed or replaced."}
                <br />
                <button type="button" class="ui orange button" onClick={() => void run("publish", async () => {
                  const done = await publishModule(s().key, module(), target(), changes().trim());
                  setChanges("");
                  setNote({ kind: "positive", text: done.message });
                  setPublished(published() + 1);
                  props.onPublished();
                })}>Yes, publish it</button>
                <button type="button" class="ui basic button" onClick={() => setAsking(false)}>Not now</button>
              </div>
            </Show>
          </>
        )}
      </Show>
      <Show when={note()}>{(n) => <div class={`ui ${n().kind} message visible`} role="status">{n().text}</div>}</Show>
      <Show when={store()?.token_set && store()?.namespaces.length ? `${store()?.key} ${store()?.namespaces.join(" ")} ${published()}` : null} keyed>
        {(_) => <StorePublished store={store()!} onChanged={() => props.onPublished()} />}
      </Show>
    </section>
  );
}

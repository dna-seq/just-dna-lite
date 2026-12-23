import { createResource, createSignal, Show } from "solid-js";
import { ApiError, getLocalModelSettings, saveLocalModelSettings, testLocalModelConnection } from "../api/client";

/** The *Local model* form under a Reports tab (the old app's, on its Reports tab): where a report's fifth button
 * sends a result's question. Folded; its heading says whether a model is set up. Saved through
 * `/api/settings/local-model`; the API key goes in and never comes back, so the box only says whether one is saved.
 * On a public demo the API hides the settings and nothing is drawn. */
export default function LocalModelSettings() {
  const [saved, { mutate }] = createResource(getLocalModelSettings);
  const settings = () => (saved.error ? undefined : saved());
  const [address, setAddress] = createSignal<string | null>(null);
  const [model, setModel] = createSignal<string | null>(null);
  const [key, setKey] = createSignal("");
  const [busy, setBusy] = createSignal<"save" | "test" | null>(null);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  // What the boxes show: what was typed, else what is saved.
  const shownAddress = () => address() ?? settings()?.base_url ?? "";
  const shownModel = () => model() ?? settings()?.model ?? "";
  const reason = (problem: unknown) => (problem instanceof ApiError ? problem.message : String((problem as Error).message));
  const save = async (event: Event) => {
    event.preventDefault();
    setBusy("save");
    setNote(null);
    try {
      const now = await saveLocalModelSettings({ base_url: shownAddress().trim(), model: shownModel().trim(), api_key: key().trim() || null });
      mutate(now);
      setAddress(null);
      setModel(null);
      setKey("");
      setNote({ kind: "positive", text: now.configured
        ? "Saved. Reports opened from now on carry the Local model button; reload one that is already open."
        : "Saved. No address is set, so reports carry no Local model button." });
    } catch (problem) {
      setNote({ kind: "negative", text: `Not saved: ${reason(problem)}` });
    } finally {
      setBusy(null);
    }
  };
  const test = async () => {
    setBusy("test");
    setNote(null);
    try {
      const answer = await testLocalModelConnection({ base_url: shownAddress().trim(), model: shownModel().trim(), api_key: key().trim() || null });
      setNote({ kind: answer.ok ? "positive" : "negative", text: answer.message });
    } catch (problem) {
      setNote({ kind: "negative", text: `Not tested: ${reason(problem)}` });
    } finally {
      setBusy(null);
    }
  };
  const forget = async () => {
    setBusy("save");
    setNote(null);
    try {
      mutate(await saveLocalModelSettings({ base_url: shownAddress().trim(), model: shownModel().trim(), api_key: null, clear_api_key: true }));
      setKey("");
      setNote({ kind: "positive", text: "The saved API key is removed." });
    } catch (problem) {
      setNote({ kind: "negative", text: `Not removed: ${reason(problem)}` });
    } finally {
      setBusy(null);
    }
  };
  return (
    <Show when={settings()?.available}>
      <details class="local-model-settings" id="local-model-settings">
        <summary>
          <i class="microchip icon" aria-hidden="true" />
          Local model
          <span class={`ui mini ${settings()?.configured ? "violet" : "basic"} label`}>
            {settings()?.configured ? `on: ${settings()?.model || "the server's first model"}` : "not set up"}
          </span>
        </summary>
        <p class="muted">
          Reports opened from here get a fifth button beside the four assistant links. It sends a result's question to a model
          you run yourself, such as Ollama, vLLM, LM Studio or a llama.cpp server. The question contains your DNA letters at
          those positions and goes only to this address.
        </p>
        <form class="ui form" onSubmit={(event) => void save(event)}>
          <div class="field">
            <label for="local-model-address">Server address</label>
            <input id="local-model-address" type="url" placeholder="http://127.0.0.1:11434/v1" value={shownAddress()}
                   onInput={(event) => setAddress(event.currentTarget.value)} />
            <small class="muted">An OpenAI-compatible address, usually ending in /v1. Leave empty and save to turn the button off.</small>
          </div>
          <div class="field">
            <label for="local-model-name">Model</label>
            <input id="local-model-name" type="text" placeholder="Leave empty to use the first model the server lists" value={shownModel()}
                   onInput={(event) => setModel(event.currentTarget.value)} />
            <small class="muted">The model id as the server names it, for example llama3.2 or qwen2.5:7b.</small>
          </div>
          <div class="field">
            <label for="local-model-key">API key</label>
            <input id="local-model-key" type="password" autocomplete="off" value={key()}
                   placeholder={settings()?.api_key_set ? "Already set, type to replace" : "Only if the server asks for one"}
                   onInput={(event) => setKey(event.currentTarget.value)} />
            <small class="muted">
              Saved to .env on this machine and never shown again.
              <Show when={settings()?.api_key_set}>{" "}<button type="button" class="link-button" disabled={busy() !== null} onClick={() => void forget()}>Remove the saved key</button></Show>
            </small>
          </div>
          <div class="local-model-actions">
            <button type="submit" class="ui violet button" classList={{ loading: busy() === "save" }} disabled={busy() !== null}>
              <i class="save icon" aria-hidden="true" />Save
            </button>
            <button type="button" class="ui basic violet button" classList={{ loading: busy() === "test" }} disabled={busy() !== null}
                    title="Ask the server which models it has, using the values in this form" onClick={() => void test()}>
              <i class="plug icon" aria-hidden="true" />Test connection
            </button>
          </div>
          <Show when={note()}>{(n) => <div class={`ui ${n().kind} message visible`} role="status">{n().text}</div>}</Show>
        </form>
      </details>
    </Show>
  );
}

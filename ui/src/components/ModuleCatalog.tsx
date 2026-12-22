import { createResource, For, Match, Switch } from "solid-js";
import { listModules } from "../api/client";

const KIND_WORDS: Record<string, string> = {
  weights: "variant effects",
  pharm_variants: "drug response",
  diplotypes: "gene pairs",
  pgs: "polygenic scores",
};

/** The Module Catalog page: every module this installation can run, with its version and what kind of results it
 * gives (`GET /api/modules`). Installing from the module store and publishing are still in the current app. */
export default function ModuleCatalog() {
  const [modules] = createResource(listModules);
  return (
    <section class="view">
      <div class="banner">
        <i class="book icon" aria-hidden="true" />
        <span>Modules on this machine <strong>{modules()?.length ?? ""}</strong></span>
      </div>
      <div class="catalog-body">
      <Switch>
        <Match when={modules.error}>
          <div class="ui negative message">The modules could not be read: {String(modules.error?.message)}</div>
        </Match>
        <Match when={modules.loading}>
          <p class="muted"><i class="notched circle loading icon" />Reading the modules…</p>
        </Match>
        <Match when={modules()}>
          {(list) => (
            <>
              <p class="catalog-note">
                Each analysis runs the modules you choose from this list. To install more from the module store or publish
                your own, use the Module Manager in the current app (<code>uv run start</code>).
              </p>
              <table class="ui very basic table catalog-table">
                <thead><tr><th>Module</th><th>Version</th><th>Gives</th><th>Id</th></tr></thead>
                <tbody>
                  <For each={[...list()].sort((a, b) => (a.title ?? a.name).localeCompare(b.title ?? b.name))}>
                    {(m) => (
                      <tr>
                        <td><b>{m.title ?? m.name}</b></td>
                        <td>{m.version ?? "not stated"}</td>
                        <td>{KIND_WORDS[m.lead_table] ?? m.lead_table}</td>
                        <td class="muted"><code>{m.name}</code></td>
                      </tr>
                    )}
                  </For>
                </tbody>
              </table>
            </>
          )}
        </Match>
      </Switch>
      </div>
    </section>
  );
}

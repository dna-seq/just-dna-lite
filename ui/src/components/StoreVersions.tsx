import { createResource, For, Match, Show, Switch } from "solid-js";
import { listStoreVersions, type StoreModule } from "../api/client";

const dayFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

/** A store module's versions, opened from its card: each with its date and its maker's notes, and *Install* to take
 * that one in place of what is here (the old Catalog's version choice). Asked of the store only once opened. */
export function StoreVersions(props: {
  module: StoreModule; store: string | null; busy: boolean; readOnly: boolean; onInstall: (version: string) => void;
}) {
  const [versions] = createResource(() => ({ store: props.store, here: props.module.installed_version }), (ask) => listStoreVersions(props.module, ask.store));
  const list = () => (versions.error ? undefined : versions.latest);
  return (
    <div class="store-versions">
      <Switch>
        <Match when={versions.error}><p class="muted">The versions could not be read: {String(versions.error?.message)}</p></Match>
        <Match when={list() === undefined}><p class="muted"><i class="notched circle loading icon" />Reading the versions…</p></Match>
        <Match when={list()}>
          {(all) => (
            <Show when={all().length > 0} fallback={<p class="muted">No version can be installed.</p>}>
              <ul>
                <For each={all()}>
                  {(v) => (
                    <li>
                      <div class="store-version-line">
                        <b>{v.version}</b>
                        <Show when={v.released}>{(d) => <small class="muted">{dayFormat.format(new Date(d()))}</small>}</Show>
                        <span class="spacer" />
                        <Show when={!v.installed} fallback={<span class="ui mini green label">installed</span>}>
                          <Show when={!props.readOnly}>
                            <button type="button" class="ui mini basic teal button" disabled={props.busy}
                                    aria-label={`Install version ${v.version}`} onClick={() => props.onInstall(v.version)}>Install</button>
                          </Show>
                        </Show>
                      </div>
                      <Show when={v.notes}><details><summary>What changed</summary><p>{v.notes}</p></details></Show>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
          )}
        </Match>
      </Switch>
    </div>
  );
}

import { createResource, For, Show } from "solid-js";
import { getStatus } from "../api/client";
import { Activity } from "./Activity";

const DISCLAIMER =
  "This tool is not a medical device. For research and educational purposes only. Do not use for diagnostic or medical decisions.";
// The three pages, each its own address: the app, the modules installed here, the FAQ (Anton, 2026-12-22: the last two
// were placeholders that did nothing when clicked).
const PAGES = [
  { href: "/", icon: "dna", label: "Genomic analysis" },
  { href: "/catalog/", icon: "book", label: "Module Catalog" },
  { href: "/faq/", icon: "help circle", label: "FAQ" },
];

const currentPage = (): string => {
  if (typeof window === "undefined") return "/";
  const path = window.location.pathname.replace(/\/?$/, "/");
  return PAGES.find((page) => page.href !== "/" && path.startsWith(page.href))?.href ?? "/";
};

/** The top bar, logo and name, the research-use label, the demo
 * label on a public demo, and the page menu centred: the current page is a tab that opens into the tinted workspace
 * below it (docs/ui_mockups/old_ui_tabs.html, Anton 2026-12-21). */
/** The app's address with the folder kept (`?user=`), so the logo never throws a person back to the first folder. */
const home = (): string => {
  if (typeof window === "undefined") return "/";
  const user = new URLSearchParams(window.location.search).get("user") ?? window.sessionStorage.getItem("jdl-user");
  return user ? `/?user=${encodeURIComponent(user)}` : "/";
};

// The folder can change after the header is drawn, so a link home takes its address again as it is reached.
const freshHome = (event: Event) => { (event.currentTarget as HTMLAnchorElement).href = home(); };

export default function AppHeader() {
  const [status] = createResource(getStatus);
  return (
    <header class="topbar">
      <div class="topbar-brand">
        <a class="topbar-home" href={home()} onPointerDown={freshHome} onFocus={freshHome}>
          <img src="/images/just_dna_seq.jpg" alt="" />
          <span>just-dna-lite</span>
        </a>
        <span class="ui small red label" title={DISCLAIMER}>Medical Disclaimer / RUO</span>
        <Show when={!status.error && status()?.immutable_mode}>
          <span class="ui small yellow label" title="A public demo: it shows public genomes only.">Public Demo</span>
        </Show>
        <a class="topbar-source" href="https://github.com/dna-seq/just-dna-lite" target="_blank" rel="noopener"
           title="Source code on GitHub" aria-label="Source code on GitHub"><i class="github icon" aria-hidden="true" /></a>
      </div>
      <nav class="topbar-nav" aria-label="Pages">
        <For each={PAGES}>
          {(page) => (
            <a class={`nav-tab ${page.href === currentPage() ? "nav-tab-active" : "nav-tab-inactive"}`} href={page.href === "/" ? home() : page.href}
               onPointerDown={page.href === "/" ? freshHome : undefined} onFocus={page.href === "/" ? freshHome : undefined}
               aria-current={page.href === currentPage() ? "page" : undefined}>
              <i class={`${page.icon} icon`} aria-hidden="true" />
              {page.label}
            </a>
          )}
        </For>
      </nav>
      {/* Shown until the server says this is a public demo (which runs nothing): a status that is slow or fails must not
          hide what is going on, since that is when the machine is busy. */}
      <Show when={status.error || !status()?.immutable_mode} fallback={<div class="topbar-spacer" />}><Activity /></Show>
    </header>
  );
}

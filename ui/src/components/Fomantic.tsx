import type { JSX } from "solid-js";

// Small pieces of the current app's look (docs/DESIGN.md), shared by the sample and cohort views.

/** The gradient banner over the main area, as the current app's "Results for" header. */
export function Banner(props: { icon: string; lead: string; title: string }) {
  return (
    <div class="banner">
      <i class={`${props.icon} icon`} aria-hidden="true" />
      <span>
        {props.lead} <strong>{props.title}</strong>
      </span>
    </div>
  );
}

/** A message box with a big icon (Fomantic's icon message): `info`, `negative`, `warning` or plain. */
export function Notice(props: { icon: string; kind?: "info" | "negative" | "warning" | "positive"; children: JSX.Element }) {
  return (
    <div class={`ui icon message ${props.kind ?? ""}`}>
      <i class={`${props.icon} icon`} aria-hidden="true" />
      <div class="content">{props.children}</div>
    </div>
  );
}

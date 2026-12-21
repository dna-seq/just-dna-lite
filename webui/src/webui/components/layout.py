from __future__ import annotations

import reflex as rx
from just_dna_pipelines.module_config import is_immutable_mode as _check_immutable
from webui.features import module_creator_available


def fomantic_icon(name: str, size: int | str | None = None, color: str | None = None, style: dict | None = None) -> rx.Component:
    """
    Fomantic UI icon component.
    Replaces rx.icon because Lucide icons often fail to load or give warnings.
    
    Args:
        name: The Fomantic UI icon name (e.g. "dna", "heart", "cloud upload")
        size: Font size (e.g. 24, "1.5rem")
        color: Icon color (CSS color)
        style: Additional CSS styles
    """
    # Mapping some common Lucide names to Fomantic names if they differ
    mapping = {
        "circle-check": "check circle",
        "circle-x": "times circle",
        "circle-alert": "exclamation circle",
        "circle-play": "play circle",
        "cloud-upload": "cloud upload",
        "file-text": "file alternate",
        "refresh-cw": "sync",
        "external-link": "external alternate",
        "chart-bar": "chart bar",
        "git-fork": "fork",
        "trash-2": "trash alternate",
        "sliders-horizontal": "sliders",
        "folder-output": "folder open",
        "plus-circle": "plus circle",
        "folder-x": "folder open",
        "heart-pulse": "heartbeat",
        "activity": "heartbeat",
        "zap": "bolt",
        "droplets": "tint",
        "pill": "pills",
        "book-open": "book open",
        "chevron-up": "chevron up",
        "chevron-down": "chevron down",
        "chevron-left": "chevron left",
        "chevron-right": "chevron right",
        "paw-print": "paw",
        "x": "times",
        "hard-drive": "hdd",
        "clipboard": "clipboard",
        "edit": "edit",
        "folder": "folder",
        "tags": "tags",
        "plus": "plus",
        "user": "user",
        "scale": "balance scale",
    }
    
    fomantic_name = mapping.get(name, name)
    
    icon_style = {"margin": "0", **(style or {})}
    if size is not None:
        # If size is numeric, assume pixels
        if isinstance(size, (int, float)) or (isinstance(size, str) and size.isdigit()):
            icon_style["fontSize"] = f"{size}px"
        else:
            icon_style["fontSize"] = size
            
    if color is not None:
        icon_style["color"] = color
        
    return rx.el.i(
        class_name=f"icon {fomantic_name}",
        style=icon_style,
    )


def github_corner() -> rx.Component:
    """
    GitHub Corners - modern SVG octocat in top-right corner.
    Based on tholman.com/github-corners with waving arm animation.
    """
    # CSS for the animation
    animation_css = """
    .github-corner:hover .octo-arm {
        animation: octocat-wave 560ms ease-in-out;
    }
    @keyframes octocat-wave {
        0%, 100% { transform: rotate(0); }
        20%, 60% { transform: rotate(-25deg); }
        40%, 80% { transform: rotate(10deg); }
    }
    @media (max-width: 500px) {
        .github-corner:hover .octo-arm { animation: none; }
        .github-corner .octo-arm { animation: octocat-wave 560ms ease-in-out; }
    }
    """
    
    # The octocat SVG paths from github-corners by Tim Holman
    svg_html = '''<svg width="80" height="80" viewBox="0 0 250 250" style="fill:#151513; color:#fff; position: absolute; top: 0; border: 0; right: 0;" aria-hidden="true">
        <path d="M0,0 L115,115 L130,115 L142,142 L250,250 L250,0 Z"></path>
        <path d="M128.3,109.0 C113.8,99.7 119.0,89.6 119.0,89.6 C122.0,82.7 120.5,78.6 120.5,78.6 C119.2,72.0 123.4,76.3 123.4,76.3 C127.3,80.9 125.5,87.3 125.5,87.3 C122.9,97.6 130.6,101.9 134.4,103.2" fill="currentColor" style="transform-origin: 130px 106px;" class="octo-arm"></path>
        <path d="M115.0,115.0 C114.9,115.1 118.7,116.5 119.8,115.4 L133.7,101.6 C136.9,99.2 139.9,98.4 142.2,98.6 C133.8,88.0 127.5,74.4 143.8,58.0 C148.5,53.4 154.0,51.2 159.7,51.0 C160.3,49.4 163.2,43.6 171.4,40.1 C171.4,40.1 176.1,42.5 178.8,56.2 C183.1,58.6 187.2,61.8 190.9,65.4 C194.5,69.0 197.7,73.2 200.1,77.6 C213.8,80.2 216.3,84.9 216.3,84.9 C212.7,93.1 206.9,96.0 205.4,96.6 C205.1,102.4 203.0,107.8 198.3,112.5 C181.9,128.9 168.3,122.5 157.7,114.1 C157.9,116.9 156.7,120.9 152.7,124.9 L141.0,136.5 C139.8,137.7 141.6,141.9 141.8,141.8 Z" fill="currentColor" class="octo-body"></path>
    </svg>'''
    
    return rx.fragment(
        # Inject animation CSS
        rx.el.style(animation_css),
        # GitHub corner SVG
        rx.el.a(
            rx.html(svg_html),
            href="https://github.com/dna-seq/just-dna-lite",
            target="_blank",
            class_name="github-corner",
            aria_label="View source on GitHub",
            style={
                "position": "fixed",
                "top": "0",
                "right": "0",
                "zIndex": "2000",
            },
        ),
    )


def _nav_tab(label: str, icon_name: str, href: str, is_active: rx.Var) -> rx.Component:
    """Navigation tab for the topbar with reactive active state."""
    base_style = {
        "display": "flex",
        "alignItems": "center",
        "padding": "10px 20px",
        "borderRadius": "10px",
        "fontSize": "1.08rem",
        "fontWeight": "600",
        "textDecoration": "none",
        "transition": "all 0.15s ease",
        "cursor": "pointer",
        "minHeight": "44px",
    }
    return rx.el.a(
        fomantic_icon(icon_name, size=20),
        rx.el.span(label, style={"marginLeft": "8px"}),
        href=href,
        style=base_style,
        class_name=rx.cond(
            is_active,
            "nav-tab nav-tab-active",
            "nav-tab",
        ),
    )


def _immutable_topbar_badge() -> list[rx.Component]:
    """Return a 'Public Demo' badge for immutable mode (called at build time)."""
    from just_dna_pipelines.module_config import get_immutable_config
    config = get_immutable_config()
    return [
        rx.el.div(
            "Public Demo",
            class_name="ui small yellow label",
            style={"margin": "0 0 0 6px"},
            title=config.disclaimer,
        ),
    ]


def topbar() -> rx.Component:
    """Top navigation bar, the page menu centred: the current page is a tab that opens into the tinted workspace
    below it (docs/DESIGN.md, "The page and its tabs")."""
    current_path = rx.State.router.page.path
    nav_tab_css = rx.el.style(
        """
        .nav-tab { color: #555; align-self: center; }
        .nav-tab:hover { background-color: #f0f0f0; color: #333; }
        .nav-tab-active, .nav-tab-active:hover {
            align-self: stretch; margin: 10px 0 -2px; padding: 0 22px !important;
            background-color: #d3ede9 !important; color: #00695c !important; font-weight: 700 !important;
            border: 2px solid #7fd3ce; border-bottom: 2px solid #d3ede9; border-radius: 10px 10px 0 0 !important;
            box-shadow: inset 0 3px 0 #00b5ad;
        }
        """
    )
    return rx.el.div(
        nav_tab_css,
        # Left: Logo
        rx.el.div(
            rx.el.a(
                rx.el.img(
                    src="/images/just_dna_seq.jpg",
                    style={"height": "40px", "width": "auto", "marginRight": "12px"},
                ),
                rx.el.span(
                    "just-dna-lite",
                    style={"fontSize": "1.4rem", "fontWeight": "700", "color": "#333", "marginRight": "12px"},
                ),
                href="/",
                style={"display": "flex", "alignItems": "center", "textDecoration": "none"},
            ),
        rx.el.div(
            "Medical Disclaimer / RUO",
            class_name="ui small red label",
            style={"margin": "0"},
            title="This tool is not a medical device. For research and educational purposes only. Do not use for diagnostic or medical decisions.",
        ),
        *(_immutable_topbar_badge() if _check_immutable() else []),
        style={"display": "flex", "alignItems": "center", "flex": "0 0 auto", "alignSelf": "center"},
        ),
        # Center: Navigation tabs
        rx.el.div(
            _nav_tab("Genomic analysis", "dna", "/", (current_path != "/modules") & (current_path != "/registry") & (current_path != "/faq")),
            *([_nav_tab("Module Manager", "boxes", "/modules", current_path == "/modules")]
              if module_creator_available() else []),
            _nav_tab("Module Catalog", "book", "/registry", current_path == "/registry"),
            _nav_tab("FAQ", "help circle", "/faq", current_path == "/faq"),
            style={"display": "flex", "alignItems": "stretch", "gap": "14px", "flex": "1 1 auto", "justifyContent": "center"},
        ),
        # Right: Spacer for GitHub corner
        rx.el.div(
            style={"width": "80px", "flex": "0 0 80px"},
        ),
        style={
            "position": "fixed",
            "top": "0",
            "left": "0",
            "right": "0",
            "height": "64px",
            "backgroundColor": "#ffffff",
            "borderBottom": "2px solid #7fd3ce",
            "display": "flex",
            "alignItems": "stretch",
            "justifyContent": "space-between",
            "padding": "0 24px",
            "zIndex": "1000",
        },
        id="topbar",
    )


def fomantic_stylesheets() -> rx.Component:
    """Load Fomantic UI stylesheets directly (rxconfig stylesheets may not load)."""
    return rx.fragment(
        rx.el.link(
            rel="stylesheet",
            href="https://cdn.jsdelivr.net/npm/fomantic-ui@2.9.4/dist/semantic.min.css",
        ),
        rx.script(src="https://cdn.jsdelivr.net/npm/jquery@3.7.1/dist/jquery.min.js"),
        rx.script(src="https://cdn.jsdelivr.net/npm/fomantic-ui@2.9.4/dist/semantic.min.js"),
    )


_WS_WATCHDOG_JS = """
(function () {
  'use strict';

  /* Grace after last socket closes before we treat it as a real outage.
     Reflex briefly closes+reopens sockets during normal reconnect cycles;
     gaps shorter than this are ignored entirely. */
  var CONFIRM_MS    = 5000;
  /* If Reflex never comes back after a confirmed outage, force a reload. */
  var FORCE_MS      = 30000;
  /* Don't act until the page has had time to fully hydrate. */
  var INIT_GRACE_MS = 8000;

  var startedAt       = Date.now();
  var everConnected   = false;   // true once we have seen at least one open socket
  var confirmedOutage = false;   // true once CONFIRM_MS elapsed with no open socket
  var confirmTimer    = null;
  var forceTimer      = null;
  var banner          = null;
  var sockets         = [];
  var _WS             = window.WebSocket;

  /* ── WebSocket patch ───────────────────────────────────────── */
  function PatchedWS(url, proto) {
    var ws = (proto !== undefined) ? new _WS(url, proto) : new _WS(url);
    sockets.push(ws);

    ws.addEventListener('open', function () {
      clearTimeout(confirmTimer); confirmTimer = null;

      if (confirmedOutage) {
        /* Reflex reconnected after a real outage → reload for fresh state */
        clearTimeout(forceTimer);
        window.location.reload();
        return;
      }
      everConnected = true;
      clearTimeout(forceTimer); forceTimer = null;
      hideBanner();
    });

    ws.addEventListener('close', function () {
      sockets = sockets.filter(function (s) { return s !== ws; });

      /* only react after hydration and once we have seen a healthy connection */
      if (!everConnected || confirmTimer || confirmedOutage) return;
      if (Date.now() - startedAt < INIT_GRACE_MS) return;

      var alive = sockets.some(function (s) {
        return s.readyState === 0 || s.readyState === 1;
      });
      if (alive) return;

      /* wait briefly — Reflex may reconnect on its own */
      confirmTimer = setTimeout(function () {
        confirmTimer = null;
        var alive2 = sockets.some(function (s) {
          return s.readyState === 0 || s.readyState === 1;
        });
        if (alive2) return;   /* recovered silently, nothing to do */

        confirmedOutage = true;
        showBanner();
        forceTimer = setTimeout(function () { window.location.reload(); }, FORCE_MS);
      }, CONFIRM_MS);
    });

    return ws;
  }

  PatchedWS.CONNECTING = 0; PatchedWS.OPEN = 1;
  PatchedWS.CLOSING   = 2; PatchedWS.CLOSED = 3;
  PatchedWS.prototype  = _WS.prototype;
  window.WebSocket     = PatchedWS;

  /* ── Banner ─────────────────────────────────────────────────── */
  function showBanner() {
    if (banner) return;
    banner = document.createElement('div');
    banner.style.cssText =
      'position:fixed;top:64px;left:0;right:0;z-index:99999;background:#c62828;' +
      'color:#fff;text-align:center;padding:10px 16px;font-size:14px;' +
      'font-family:sans-serif;cursor:pointer;letter-spacing:.3px';
    banner.onclick = function () { window.location.reload(); };
    document.body && document.body.appendChild(banner);
    var secs = Math.ceil(FORCE_MS / 1000);
    function tick() {
      if (!banner) return;
      banner.textContent =
        'Connection lost \u2014 reloading in ' + secs + 's, or click to reload now';
      secs--;
      if (secs >= 0) setTimeout(tick, 1000);
    }
    tick();
  }

  function hideBanner() {
    if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
    banner = null;
  }
})();
"""


def ws_watchdog() -> rx.Component:
    """Client-side WebSocket watchdog: auto-reloads if the Reflex connection drops."""
    return rx.script(_WS_WATCHDOG_JS)


_LIGHT_MODE_CSS = """
/* color-scheme only restyles native controls. It does not undo the `dark`
   class the color-mode provider puts on <html> for a dark OS theme, and that
   class swaps the whole Radix palette. Overriding --gray-9..12 fixed text and
   left panel backgrounds (--gray-1, --color-background, --blue-2) black.
   The `light` class on #just-dna-app-shell re-applies Radix's light palette
   for every scale, including content portaled inside the shell. */
html,
body,
[data-is-root-theme="true"],
#just-dna-app-shell {
    color-scheme: light !important;
}

#just-dna-app-shell,
#just-dna-app-shell .ui.container,
#layout-left-column,
#layout-right-column {
    color: #1f2933;
    --gray-9: #6b7280;
    --gray-10: #4b5563;
    --gray-11: #374151;
    --gray-12: #1f2933;
}

#just-dna-app-shell .ui.form .field > label,
#just-dna-app-shell .ui.checkbox label,
#just-dna-app-shell .ui.tabular.menu .item,
#just-dna-app-shell .ui.menu .item,
#just-dna-app-shell .rt-Text,
#just-dna-app-shell [role="tab"],
#just-dna-app-shell label {
    color: #1f2933 !important;
}

#just-dna-app-shell .rt-SelectTrigger,
#just-dna-app-shell .rt-CheckboxRoot,
#just-dna-app-shell .rt-SegmentedControlRoot {
    color: #1f2933 !important;
}

#just-dna-app-shell .ui.tabular.menu .active.item,
#just-dna-app-shell .ui.menu .active.item {
    color: #111827 !important;
    font-weight: 700 !important;
}

#just-dna-app-shell .ui.disabled,
#just-dna-app-shell .ui.disabled *,
#just-dna-app-shell button:disabled,
#just-dna-app-shell input:disabled,
#just-dna-app-shell select:disabled,
#just-dna-app-shell [aria-disabled="true"] {
    color: #4b5563 !important;
    opacity: 0.72 !important;
}

#just-dna-app-shell .ui.message,
#just-dna-app-shell .ui.segment,
#right-panel-tab-content,
#segment-prs {
    color: #1f2933;
}

#just-dna-app-shell .ui.message .header,
#just-dna-app-shell .ui.segment .header,
#segment-prs .header,
#segment-prs strong {
    color: #111827 !important;
}
"""


WORKSPACE_TINT = "#d3ede9"

# The tab look Anton approved (2026-12-21, docs/ui_mockups/old_ui_tabs.html, corners rounder than the mock):
# the results panel starts with its gradient banner, which holds New analysis; the chosen sample card joins the panel
# by a teal bridge; the open tab and its content share one teal outline while closed tabs stay grey and flat.
_TAB_LOOK_CSS = """
#layout-right-column.joined { border-left: 5px solid #00b5ad; border-radius: 0 10px 10px 0 !important; padding-top: 0 !important; }
.results-banner {
    display: flex; align-items: center; gap: 12px; padding: 16px 20px; margin: 0 -16px 16px;
    background: linear-gradient(135deg, #21ba45, #00b5ad, #2185d0); color: #fff; border-radius: 0 10px 0 0;
    position: sticky; top: 0; z-index: 30;
}
/* The bridge: drawn long and clipped by the samples scroller, whose box ends at the panel's teal edge. */
#layout-left-column .sample-card.selected { position: relative; overflow: visible !important; border-radius: 10px 0 0 10px !important; }
#layout-left-column .sample-card.selected::after {
    content: ""; position: absolute; top: -1px; bottom: -1px; left: 100%; width: 400px; background: #00b5ad;
}
#layout-left-column .sample-card { border-radius: 10px !important; }
.ui.tabular.menu.sample-tabs { border-bottom: 2px solid #00b5ad; }
.ui.tabular.menu.sample-tabs .item {
    background: #f3f4f5; margin-right: 4px; border-radius: 10px 10px 0 0 !important; color: #666 !important;
}
.ui.tabular.menu.sample-tabs .active.item {
    background: #fff; color: #222 !important; border: 2px solid #00b5ad !important; border-bottom: none !important;
    margin-bottom: -2px; box-shadow: inset 0 3px 0 #00b5ad;
}
.ui.tabular.menu.sample-tabs .item .icon { color: #888; }
.ui.tabular.menu.sample-tabs .active.item .icon { color: #00b5ad; }
.ui.bottom.attached.segment.sample-tab-body {
    border: 2px solid #00b5ad; border-top: none; box-shadow: none; border-radius: 0 0 10px 10px;
}
.list-heading { font-weight: 700; color: #555; margin: 4px 0 8px; font-size: 1.05rem; }
.list-heading:not(:first-child) { margin-top: 18px; }
.new-analysis { position: relative; flex-shrink: 0; }
.new-analysis .new-analysis-button.ui.button {
    margin: 0; background: #fff; color: #333; display: inline-flex; align-items: center; gap: 6px;
}
.new-analysis-menu {
    position: absolute; right: 0; top: calc(100% + 8px); width: 25rem; max-width: 70vw; padding: 6px;
    background: #fff; color: #333; font-size: 1rem; border-radius: 10px; box-shadow: 0 6px 24px rgba(0,0,0,.25);
    z-index: 40;
}
.new-analysis-item {
    display: flex; gap: 12px; width: 100%; padding: 12px; border: none; background: none; text-align: left;
    font: inherit; color: inherit; border-radius: 10px; cursor: pointer;
}
.new-analysis-item:hover:not(:disabled), .new-analysis-item:focus-visible { background: #f3f4f5; }
.new-analysis-item:disabled { opacity: .55; cursor: default; }
.new-analysis-item small { display: block; color: #767676; margin-top: 2px; line-height: 1.35; font-size: .9rem; }
"""


def template(*children: rx.Component) -> rx.Component:
    """Main page template with Fomantic UI styling."""
    return rx.el.div(
        # Load Fomantic UI directly
        fomantic_stylesheets(),
        rx.el.style(_LIGHT_MODE_CSS),
        rx.el.style(_TAB_LOOK_CSS),
        # Auto-reload on WebSocket disconnect
        ws_watchdog(),
        # GitHub corner ribbon (top-right)
        github_corner(),
        topbar(),
        rx.el.div(
            rx.el.div(
                *children,
                class_name="ui fluid container",
            ),
            style={
                "marginTop": "64px",
                "padding": "20px",
                "height": "calc(100vh - 64px)",
                "boxSizing": "border-box",
                "overflow": "hidden",
                "backgroundColor": WORKSPACE_TINT,
            },
        ),
        style={
            "fontFamily": "'Lato', 'Helvetica Neue', Arial, Helvetica, sans-serif",
            "color": "#222",
            "colorScheme": "light",
        },
        class_name="light",
        id="just-dna-app-shell",
    )


def two_column_layout(
    left: rx.Component,
    right: rx.Component,
    joined: bool = False,
) -> rx.Component:
    """
    Two-column layout with independently scrollable columns.

    Left column is narrow (files), right column is wide (tabbed content).
    Uses flexbox for reliable horizontal layout. ``joined`` (the Genomic analysis page) gives the right column a teal
    left edge that the chosen sample card's bridge meets: the left column's scroller then reaches across the gap, so
    the bridge it draws is clipped exactly at the right column.
    """
    # 64px header + 20px padding top + 20px padding bottom
    column_height = "calc(100vh - 104px)"
    gap = 20

    column_card = {
        "height": column_height,
        "backgroundColor": "#ffffff",
        "borderRadius": "10px",
        "boxShadow": "0 1px 2px rgba(0,0,0,0.1)",
        "boxSizing": "border-box",
    }
    scroller = {
        "height": "100%",
        "overflowY": "auto",
        "overflowX": "hidden",
        "boxSizing": "border-box",
        "padding": f"16px {16 + gap}px 16px 16px" if joined else "16px",
        "marginRight": f"-{gap}px" if joined else "0",
    }

    return rx.el.div(
        # Left Column (width: ~30%) - slightly wider for metadata fields
        rx.el.div(
            rx.el.div(left, style=scroller, id="layout-left-scroller"),
            style={**column_card, "flex": "0 0 30%", "minWidth": "320px", "maxWidth": "420px"},
            id="layout-left-column",
        ),
        # Right Column (width: ~70%, flexible)
        rx.el.div(
            right,
            style={**column_card, "flex": "1 1 70%", "minWidth": "500px", "overflowY": "auto",
                   "overflowX": "hidden", "padding": "16px"},
            id="layout-right-column",
            class_name="joined" if joined else "",
        ),
        style={
            "display": "flex",
            "flexDirection": "row",
            "gap": f"{gap}px",
            "width": "100%",
            "alignItems": "stretch",
        },
        id="two-column-layout",
    )


def three_column_layout(
    left: rx.Component,
    center: rx.Component,
    right: rx.Component,
) -> rx.Component:
    """
    Three-column layout with independently scrollable columns.
    
    Uses flexbox for reliable horizontal layout with dividers between columns.
    
    DEPRECATED: Use two_column_layout with tabs instead.
    """
    # 64px header + 20px padding top + 20px padding bottom
    column_height = "calc(100vh - 104px)"
    
    # Common column styles
    column_base = {
        "height": column_height,
        "overflowY": "auto",
        "overflowX": "hidden",
        "padding": "16px",
        "backgroundColor": "#ffffff",
        "borderRadius": "4px",
        "boxShadow": "0 1px 2px rgba(0,0,0,0.1)",
    }
    
    # Divider style
    divider_style = {
        "width": "1px",
        "backgroundColor": "#e0e0e0",
        "margin": "0 10px",
        "flexShrink": "0",
    }
    
    return rx.el.div(
        # Left Column (width: 30%)
        rx.el.div(
            left,
            style={**column_base, "flex": "0 0 30%", "minWidth": "280px"},
            id="layout-left-column",
        ),
        # Divider
        rx.el.div(style=divider_style),
        # Center Column (width: 40%)
        rx.el.div(
            center,
            style={**column_base, "flex": "0 0 35%", "minWidth": "320px"},
            id="layout-center-column",
        ),
        # Divider
        rx.el.div(style=divider_style),
        # Right Column (width: 30%)
        rx.el.div(
            right,
            style={**column_base, "flex": "1 1 30%", "minWidth": "280px"},
            id="layout-right-column",
        ),
        style={
            "display": "flex",
            "flexDirection": "row",
            "gap": "0",
            "width": "100%",
            "alignItems": "stretch",
        },
        id="three-column-layout",
    )

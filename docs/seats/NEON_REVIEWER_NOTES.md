# Neon reviewer notes

State, not rules. Priming: `NEON_REVIEWER.md`, beside this file.

## State, 2027-01-02

- **Seated:** Live on Antigravity (Gemini Neon XHigh) as `just-dna-lite/neon-reviewer` (`seats` plugin
  `0.8.61`, `manuscript-skills` plugin `0.107.0` installed and verified in `~/.gemini/config/plugins/`).
- **Worktree:** `.worktrees/neon-reviewer` (detached from `origin/main`; root checkout holds `correspondence`
  commits and is untouched).
- **Open requests:** None currently pending.
- **Completed on 2027-01-02:**
  - **Kit parity (`winternewt/agent-seat-blueprints`):** Merged PR #2368 (`6eb631a85`) and opened follow-up
    PR #2521 (`fix/antigravity-live-gaps`) fixing live-session gaps (`held_racks`, `restart`, `SessionStart`
    base injection, `loaded_version`, `watch.automode` scoping).
  - **`glucose-forecasting-metabonet/writer` (`658409517`):** Audited raw results and delivered
    `docs/manuscript/write/draft.neon.md` and `draft.neon-notes.md`; `writer` confirmed all 8 factual catches
    held and merged our draft as the master for round 0.5 (`57cc494bf`, `658417620`).
  - **`just-dna-lite/writer` Paper 1 v0.9 (`658410332`):**
    - Step 1 independent result audit (`docs/manuscript/v0.9/reviews/neon-0102/step1-audit.md`) sent first
      (`658418976`); `writer` verified every catch and landed the numeric corrections on `main` (`5df5c67c`,
      `0f28b414`, `d26ed64e`).
    - Step 2 full-paper rewrite (`docs/manuscript/v0.9/reviews/neon-0102/rewrites.md`) reconciled against
      `d26ed64e` in `writer`'s exact requested order (Abstract, Intro, 3.1, 4.6, then 2, 3, 4.0–4.5, 5,
      Backmatter; all 105 top-level `@rev` blocks covered: 46 rewritten, 59 kept as is; all four requested
      `(c)` sentences highlighted with exact primary source lines; every touched `v0.8/comments.yaml` quote
      logged). Verified whole-paper with `guard.py` (0 unintended diffs) and `style_profile.py` (0 added
      patterns, `C1` negative parallelism 10 -> 0, `I11` 3 -> 0, `G1` 1 -> 0, 0 em-dashes, 0 internal codes).
- **Previous work in this session (2026-12-27, pre-seat):** Independent verification of seven draft
  author emails against primary papers, supplements, and text extracts.

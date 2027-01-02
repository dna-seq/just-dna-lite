# Neon reviewer notes

State, not rules. Priming: `NEON_REVIEWER.md`, beside this file.

## State, 2027-01-02

- **Seated:** Live on Antigravity (Gemini Neon XHigh) as `just-dna-lite/neon-reviewer` (`seats` plugin
  `0.8.61`, `manuscript-skills` plugin `0.107.0` installed and verified in `~/.gemini/config/plugins/`).
- **Worktree:** `.worktrees/neon-reviewer` (detached from `origin/main`; root checkout holds `correspondence`
  commits and is untouched).
- **Open requests:** None currently pending.
- **Completed on 2027-01-02:**
  - **Kit parity (`winternewt/agent-seat-blueprints`):** Merged PR #2368 (`6eb631a85`); opened PR #2521
    (`fix/antigravity-live-gaps`) and addressed `agents-kit/lead-codex`'s review in `230c36fea` (restricted
    strict `held_racks` PID check to process clients, enforced native conversation and caller IDs in `ours()`,
    added outside-repo strict lookup tests, added `docs/CHANGELOG.md` entry; 218 pytest passed, parity &
    diff-check clean; commented on PR #2521).
  - **`just-dna-lite/writer` Paper 1 v0.9 (`658410332`, `658427016`, `658430582`):**
    - Pass 1: Step 1 audit (`step1-audit.md`, `5df5c67c`) + Step 2 rewrites (`rewrites.md`, `3388f0a8`);
      `writer` merged 45 of 46 segments (`98d7d81d`).
    - Pass 2 (`docs/manuscript/v0.9/reviews/neon-0102/rewrites-2.md`): 41 of 105 outer `@rev` blocks refined
      for first-mention explanations, logical flow/transitions (including `@rev ST5`), and thinning numbers/noun
      chains with every moved number verified in its Table/Figure/Supplement; 0 em-dashes, 0 `"this, not that"`,
      0 `"caller"` on our platform, 0 claim strengthening, all 25 touched `v0.8/comments.yaml` quotes logged.
      Flagged `@rev JP1` vs Section 4.6 `just-pipelines` discrepancy for `writer`.
  - **`glucose-forecasting-metabonet/writer` (`658409517`, `658473413`, `658474819`):**
    - Round 0.4 -> merged as master for round 0.5 (`57cc494bf`).
    - Post-v0.8 Methods, Discussion, Intro & full-flow pass delivered to `docs/manuscript/write/draft.neon.md`
      and `draft.neon-notes.md` (`658481240`): cut number+citation density by 33% (`12.58 -> 8.42`/100 words),
      added 20 first-mention glosses, fixed 4 factual/consistency catches (incl. open-loop vs closed-loop `+39 mg/dL`
      attribution in Discussion §3 and `24 -> 25` model families), and itemized 6 prose-only numbers for
      `supplement.md`.
  - **`entropy-age` (`658442062`, `658446191`, `658451931`):** Delivered grounded story review, puzzle audit,
    5-Act restructuring plan, verdict to promote S30 Panel a to Main Figure 5 (catching `-0.62 -> -0.61` in
    Row 4 and missing Test 1 `shield_split` in `paper.md` Results), and 5 follow-up analysis ideas to
    `#entropy-age>paper` (`658479615`).
- **Previous work in this session (2026-12-27, pre-seat):** Independent verification of seven draft
  author emails against primary papers, supplements, and text extracts.

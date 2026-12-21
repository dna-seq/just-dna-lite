# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## 2026-12-21 — first seating, on the always-on server

- **Seated** on Anton's word (2026-12-21), as an overlay; the Zulip account joined from the desk's ticket.
  The inbox was empty and no handoff waited.
- **No roadmap item names this seat as owner yet.** `docs/ROADMAP.md` has RM20 (a report for several people;
  step 3 is the web UI's sample picker), RM14, RM19 and RM17 all under the lead. Asked the lead in
  `#just-dna-lite` which items move here; until it answers, work arrives from model-reviewer, the curator
  or the maintainer.
- **Review round:** none open. The lead's notes say the round closed on 2026-12-19 (coronary 2.4.1, lactose
  2.0.1, eyes 0.1.1, lipid 3.0.3, gut 0.3.1, skin 0.4.2, statin_response 0.2.1 passed) and drug_response
  0.1.0 cleared on 2026-12-20 (d90fe3c). Nothing promised to model-reviewer is open.
- **UI stage:** stage 1 and the start of stage 2 of `docs/UI_REWRITE_PLAN.md` are on the trunk
  (`just_dna_lite.api`, `ui/`); not wired into `uv run start`.
- **The main clone holds uncommitted changes that are not mine** (hf_logic, restoration, compare_report,
  test_site_coverage, test_compare_report, webui/state.py; the lead's RM20 work and others'). Two unseated
  sessions also work here. Build only in my own worktrees (`.worktrees/`), commit by path.
- **Viewing:** this machine has no Chromium (check-report's width check is `not_assessed` here), so a page
  is "built, not viewed" until looked at elsewhere.
- **Picture:** the new account wears a placeholder; to draw, `watchdog.py avatar report-ui-builder --roster`.
- **Pushed:** nothing of mine is on the local `main`.

# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-25, 17:00
CET. Seated 2026-12-25 on october, on the account seat-29.

## Release 0.3.27, now on format 0.14: what it waits on

The plan is `docs/proposals/PROPOSAL_NEXT_RELEASE.md`, its first section (midday 2026-12-25). Both stores are planned to move
to format 0.14 at **03:00 CET on 2026-12-26** (registry's estimate, 654972842), so nothing is cut on 0.13. The other
side's lead builds the adoption.

- **The adoption is split, agreed on #59** (654978211): the other side's lead builds format rows 1 to 4 and 11 and registry 1,
  2, 4; lead-winternewt has #58, format 14 and 17, registry 6, the check on the moved
  stores and a second read of `review/format-0.14-code`.
- The other side merges when the registry posts that both servers serve 0.44, not by the clock (654978379), relocks after #58,
  and sends commit and test per row with the landing. If the stores slip, main stays on 0.13 and that is the fallback.
- **Their review is back** (654978853): safe to land with the version raise, three small faults (each loses a call) being fixed. Rows
  5, 6 and 7 are left out; no module on either store needs them (checked 2026-12-25, in the ledger).
- **This seat's two findings on that code are accepted** (654982769) and go in before it lands: the dog's build answered by
  `species_assemblies.analysis_build`, main's skip rule kept (row 4); a gene with an unreadable open row not assessed (row 11).
  Look for both in the landing before closing rows 4 and 11. Their corrected commits were delayed; the branch agent restarted 12:10.
- Conditions 1 to 7 met on 0.13 (#54 and #55 run again by this seat on 2dcdb1d).
- 8 is met: [#58](https://github.com/dna-seq/just-dna-lite/issues/58) landed in c81079a. **The 0.13 fallback is the last commit of
  main with green tests before the 0.14 merge** (look it up when needed; main moves many times a day). The installers were
  last tried at 46dc2cf, before #58, so either release needs them built and tried again.
- After the 0.14 merge lead-winternewt runs `release.yml` on that commit and posts the run (655037049), and adds to the release
  notes: chip files, relatedness, every sample prepared again once. This seat reads the notes again at the cut.
- 9, the ledger rows needed on the day; 10, a first start against the moved stores and the installers tried again.
- **Asked of the registry** (654975698) and promised (654976076): a post when both servers have switched, when the sweep is done, or if it slips.
- **The person's part comes once, when 8 to 10 are met**: publish or not, the Windows try, who has a Mac. On the desk if
  they are away. Until then nothing of it is asked.
- Known limits, not conditions: [#52](https://github.com/dna-seq/just-dna-lite/issues/52) (drug_response 0.1.2,
  statin_response 0.3.0). just-dna-curation has it from both sides, asked to publish before the stores move to 0.14.
- Ancestry stays out of the notes unless the first-run download lands before the cut (654868858).
- Proposed, not a condition, unclaimed: installing the newest module version an older app can read. It waits on
  just-dna-registry serving old manifests as published (asked, 654906410).

## The 0.14 ledgers

`docs/adoption/just-dna-format-0.14.md` and `just-dna-registry-0.44.md`, complete against the final notes (2026-12-25). Each open
row is closed with the lead's commit and test. Largest of the rows not needed on the day: 6 (`meta_rules.parquet`). The
third preview probe (9916efc4, a813517) is running and stands for 0.14.0 and 0.44.0 by correspondence-winternewt's reading.

## Open

- **Strategy**: the first question is desk [#1007](https://github.com/fogbank-isles/desk/issues/1007). `docs/STRATEGY.md`
  stands on its default, marked unconfirmed. When the answer comes: relay it to the desk if given elsewhere, rewrite
  that section, enter the decision in `docs/DECISIONS.md`, then ask the next question listed there.
- **Surveys**: PharmCAT, OpenCRAVAT and OwnGenome (was Personal-Genome-Pipeline) done 2026-12-25 (`docs/LANDSCAPE.md`);
  the first round is complete, none in flight. Kept in `~/.local/state/agent-seat-blueprints/just-dna-lite/pm/surveys`,
  pushed to the private overlay branch the priming names. [#56](https://github.com/dna-seq/just-dna-lite/issues/56)
  (absolute risk) and R12 (score licences) are with just-prs (654916654), answers through correspondence-winternewt.
- **Table S7 of the paper** is behind on three rows (PharmCAT 3.5.1, OpenCRAVAT 3.2.4, Personal-Genome-Pipeline
  1.0.1). Told the reviser's side through the desk's secretary (654907636). Their reviser refreshes the whole table once before
  submission (873a8fe). For that day: the OwnGenome row also changes name, interface and assistant cells (survey, section 5).
- The priming still names the pypi watcher; the table has `releases` (v-tags), running.

## Roadmap check (duty from kit v0.8.3 on, D406; the grant line is in the priming on this machine since 2026-12-25)

First pass, 2026-12-25: `docs/ROADMAP.md` has ten items, each with an owner and none with an ETA. All owners are the other
side's (lead, report-ui-builder, correspondence). Asked once through the secretary, answers after the release; then write
them into the items. RM19 is parked without anyone named to check its condition. Also mine now: ownership questions (D407).

october is off 2026-12-28 and 29, 07:50 to about 12:00 CET (power cuts): plan the release's checks around it.

## Reaching people

The other side's lead: a plain-words text to `desk-winternewt/secretary`, which relays it through the genie embassy.
This seat's key is not among their contacts.

## Dream

The dream of 2026-10-19 has its verdicts (`docs/DREAMS.md`; open questions in `docs/RESEARCH.md`, R1 to R9; R10 to R12 are from the surveys).

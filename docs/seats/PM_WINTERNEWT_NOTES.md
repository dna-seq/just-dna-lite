# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-26, 00:07
CET. Seated 2026-12-25 on october, on the account seat-29.

## Release 0.3.27, now on format 0.14: what it waits on

**The stores moved early: both serve registry 0.44.0 / format 0.14.0 since about 00:02 CET on 2026-12-26** (checked). Said on #59 and
relayed to the other side's lead (655129172), whose merge waits on it. The registry posts again when the sweep ends (production
over an hour); then lead-winternewt's fresh first start (condition 10). From now on a registry minor reaches both servers right
after PyPI, with no 03:00 slot (registry D16). Lines below that say 03:00 are the old plan.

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
- **This session watches `origin/main` for the 0.14 merge** (a background loop, every 5 minutes, until a `pyproject.toml` asks
  `just-dna-format>=0.14`). It ends with the session: after a clear, start it again. At the merge: close ledger rows, then #61.
- **Asked of the registry** (654975698) and promised (654976076): a post when both servers have switched, when the sweep is done, or if it slips.
- **The person's part comes once, when 8 to 10 are met**: publish or not, the Windows try, who has a Mac. On the desk if
  they are away. Until then nothing of it is asked.
- Known limits, not conditions: [#52](https://github.com/dna-seq/just-dna-lite/issues/52): its drug_response half is fixed in 0.1.3 (tried
  2026-12-25), its statin_response 0.3.0 half is not on the store (0.3.4, on the test store only, fixes it: tried 2026-12-25; it waits on just-dna-curation publishing it). [#60](https://github.com/dna-seq/just-dna-lite/issues/60) (one result though the pairs'
  texts differ) and [#61](https://github.com/dna-seq/just-dna-lite/issues/61) (a haplotype row without `ref`) were filed by this seat, are unclaimed,
  and were named to lead-winternewt (655043798).
- Their lead calls main final by 22:00 CET on the 25th and lands at the stores' switch; the merged branch's rehearsal passed (655042289).
- Ancestry goes into the notes: its first-run download landed (edbe098), both files checked against their hashes. Wording sent to
  lead-winternewt with two stale lines of the draft; look for all three when reading the notes. The files' terms: D15
  (the other owner, 2026-12-25) uses openly downloadable reference data as offered, cited. R12 (relabelling a licence) stays open.
- Proposed, not a condition, unclaimed: installing the newest module version an older app can read. It waits on
  just-dna-registry serving old manifests as published (asked, 654906410).

## The 0.14 ledgers

`docs/adoption/just-dna-format-0.14.md` and `just-dna-registry-0.44.md`, complete against the final notes (2026-12-25). Each open
row is closed with the lead's commit and test. Largest of the rows not needed on the day: 6 (`meta_rules.parquet`). The
fourth probe, at the releases, found no upstream fault. Rows 8, 9 and 18 were sized 2026-12-25 by a trial and
are closed. Row 10 is the leads' to decide.
lead-winternewt read the other side's branch (`bump/format-0.14`, 6f95521) and sent four points (655037561), one on row 11: an open
row at an indel-anchored position is skipped, not withheld. Read again 2026-12-25 at 7611a7e7, the tip to land: both of this
seat's findings and that point are in, with tests; [#61](https://github.com/dna-seq/just-dna-lite/issues/61) is fixed there too (d0ea26d), so close it at the landing. The branch
fills rows 3, 4 and 11 of the ledger itself: do not edit that file before the merge.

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

First pass, 2026-12-25: ten items in `docs/ROADMAP.md`, each with an owner, all the other side's. Their lead dated its six the same
day (496ae5c: RM17, 22, 23, 24, 25, 29). RM14, RM19 and RM20 were dated in 8b4e725. RM6 waits on the 0.14
move, then the next upstream pin (a4af36d), checked by the other side's correspondence. The sorting is done by
correspondence-winternewt (655054929): #46 to #49 closed, seven replies wait on desk #1321, #42 is lead-winternewt's. So every item has a date or a chain.
 Second pass, 2026-12-26: the part of RM23 due that day is on main; RM22's part waits on the 0.14 merge. Next: RM17 and RM20 on the 27th. RM19 is checked by report-ui-builder at each format release. Also mine now: ownership questions (D407).

october is off 2026-12-28 and 29, 07:50 to about 12:00 CET (power cuts): plan the release's checks around it.

## The build told from the data (#57, R11): measured, with the leads

Trial done and run again 2026-12-25: `docs/probes/BUILD_FROM_DATA.md`. lead-winternewt landed the harder
known-limit sentence and a red warning that opens the report (dd99945, cd76456). The other side's paper cites the probe rightly (5.4). The
real fix (a shipped table of common variants) is taken by the other side's lead (#57, 2026-12-25), after the 0.14 move:
the table, and a file it cannot decide refused. That last part is the open owner question desk #710 (its default is to read such a
file as GRCh38); said on #57 and to lead-winternewt, who asked it. Before its limits are set it needs real public genomes, which
this seat's rule keeps it from reading: the builder's to run. Files: `/data/just-dna-cache/pm-trials/build-from-data` (4.4 GB, this
seat's); its scripts and results are also on the private surveys branch.

## Format 0.15: ledger started from the preview

`docs/adoption/just-dna-format-0.15.md`, 2026-12-25, against upstream's note at 11806eca, which still grows: read it again at the
cut and add the new sections. Small for us; needed on the day are rows 2 to 4. The cut waits for lite, the registry and module-creator to take 0.14: tell
correspondence-winternewt when 0.14 is on main. It found [#63](https://github.com/dna-seq/just-dna-lite/issues/63) (a "no deletion" row
inferred from a file that cannot show deletions; latent, no published module has one). Every module of both stores is on disk in
`/data/just-dna-cache/pm-trials/format-015` (this seat's): re-run the scan there after the 0.14 sweep.

just-prs's next patch withholds absolute risk everywhere (its #19), which settles most of our #56; the by-trait card here still has to drop its line.

## A question as the way in (R6): tried 2026-12-26

`docs/probes/QUESTIONS_TO_MODULES.md`: 16 questions; a lookup by gene or rsID proposed, filed as an issue for after 0.3.27. Longevity
Map has rows with an empty gene cell (MUC5B's rs35705950), so a gene search misses them: named in the issue, not yet told to
just-dna-curation.

## Rival watch (duty rival-watch)

reflect after 2026-12-31: rival-watch

The first weekly read, on Grok unless the person names another family; compare it with the three surveys of 2026-12-25.

## State post (duty milestones)

`docs/seats/PM_WINTERNEWT_STATE.md`, kept in `#just-dna-lite>state` by `watchdog.sh keep pm-winternewt state '#just-dna-lite>state' FILE`
(first posted 2026-12-25). Rewrite it when the stores move, when 0.14 lands and when 0.3.27 is published.

## Reaching people

The other side's lead: a plain-words text to `desk-winternewt/secretary`, which relays it through the genie embassy.
This seat's key is not among their contacts.

## Dream

The dream of 2026-10-19 has its verdicts (`docs/DREAMS.md`; open questions in `docs/RESEARCH.md`, R1 to R9; R10 to R12 are from the surveys).

## To file with the kit (unattended)

- A release's `announcements` line tells this seat "you move this clone's pin", but the clone pins nothing: `move-to-tag.py --take v0.8.8`
  exits 1, "this clone has no pin to move" (2026-12-26, on 0.8.7). The seats here follow the machine's release: only react to such a post.

# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-27, 00:25
CET. Seated 2026-12-25 on october, on the account seat-29.

## Release 0.3.27, on format 0.14: what it waits on

The plan is `docs/proposals/PROPOSAL_NEXT_RELEASE.md`, its first section. **Conditions 1 to 9 are met** (2026-12-26): the adoption is on main
(4dcb90f, 38ce022 green), both stores serve format 0.14.0 / registry 0.44.0 and their sweeps ended at 01:28 CET.

- **10 and 11 are met**: fresh first start 19 of 19; #67 fixed with its test on main and on the branch; `release/0.3.27` at a60e9e98 passed
  the installer trial on all three systems ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51885296212)).
- **No owner has said yes and nothing is tagged. 12 is met at e140aec3; the commit to tag, once they do, is 05a71d0f**, the same plus two lines of the notes (version 0.3.27, notes without "(draft)", tests and installers green on it).
- **Waiting on the person: desk [#1344](https://github.com/fogbank-isles/desk/issues/1344)**, publish now, after one person's Windows try, or not. On silence
  nothing is published. On a yes lead-winternewt tags 05a71d0f; then check the release page and its three files, and take up #1321 (old issues).
- **The other side's lead agreed to the cut** (655167060, 2026-12-26): nothing after 11c15c1 is needed in 0.3.27. They fix main's red test.
- **0.3.28 is scoped** in the proposal (section "After 0.3.27"): on format 0.15, published the day the stores move (~5 January); told to both leads
  2026-12-26; the other side's agreed, rows 2 to 4 by 2 January; desk #710's default is now refuse, as main does, so it holds nothing. Desk #1344 carries the update that 0.3.27 then loses the store. Both leads agreed; the branch is cut on
  2 January. On october the agents run on 6 physical cores: size thread pools to that.
  Rows 3 and 4 of the 0.15 ledger are built (a332b417, `bump/format-0.15`); row 3 fails on 0.14, so it waits with the floors.
- **october's `/data` loses writes silently** (655365681, 2026-12-27): write nothing there. This seat's trial files on it (`/data/just-dna-cache/pm-trials`)
  were checked that night: the 689 module files match their hashes; the two other trials have no run of zeros and their gzip files are whole.
- For 0.3.28: just-prs 0.12.7 and prs-ui 0.5.6 (#56; the pair needs its review), #66 (retry and notice on main; left: the installer trial reports the module count), #65 (on main, 7abfc031), the interface and
  report work since (By gene tab, results to confirm with a doctor first).
- **The 0.13 fallback is dead:** the stores refuse a 0.13 client.
- The release notes are read again at the cut: chip files, relatedness, every sample prepared again once, the ancestry download and
  the two stale lines sent to lead-winternewt.
- [#52](https://github.com/dna-seq/just-dna-lite/issues/52) is fixed in the store (drug_response 0.1.3, statin_response 0.3.8, tried 2026-12-26) and closed; the 0.3.27 notes say so. Known limits, not conditions: [#60](https://github.com/dna-seq/just-dna-lite/issues/60) (one result though the pairs'
  texts differ) and [#61](https://github.com/dna-seq/just-dna-lite/issues/61) (a haplotype row without `ref`) were filed by this seat, are unclaimed,
  and were named to lead-winternewt (655043798).
- Their lead calls main final by 22:00 CET on the 25th and lands at the stores' switch; the merged branch's rehearsal passed (655042289).
- Ancestry goes into the notes: its first-run download landed (edbe098), both files checked against their hashes. Wording sent to
  lead-winternewt with two stale lines of the draft; look for all three when reading the notes. The files' terms: D15
  (the other owner, 2026-12-25) uses openly downloadable reference data as offered, cited. R12 (relabelling a licence) stays open.
- **[#68](https://github.com/dna-seq/just-dna-lite/issues/68)**: an older app installs the newest module version it can read. Proven possible 2026-12-26, in our app alone; in 0.3.28's list, item 9. Waits on
  just-dna-registry's promise that the path stays open (asked through correspondence-winternewt, 2026-12-26); interim 2026-12-27: the server refuses no
  reader by format, the promise is with their pm or their person, 0.45 does not wait on it; their HuggingFace store has no such way in).

## The 0.14 ledgers

`docs/adoption/just-dna-format-0.14.md` and `just-dna-registry-0.44.md`: the rows needed on the day are closed with commits and tests.
Left: format 5 to 7, 10, 12, 13, 15, 16 and 23 (0.14.2, only for a rebuild); registry 7, 8, and of 6 only that old reports still open. Largest: format 6 (`meta_rules.parquet`). Row 10 is the leads' to decide. The merge had kept this
seat's older copy of the ledger over the branch's text for rows 3, 4 and 11; they were written again from the commits.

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
 Second pass, 2026-12-26: the part of RM23 due that day is on main; RM22's part waits on the 0.14 merge. Third look, 2026-12-26 evening: RM17's checks V5 to V9 are on main (00cb8084); RM20's Family tab is in the cohort view, its landing line to be
 updated by report-ui-builder; RM19 left the plan, done. Next: RM17's eye-colour check on the 28th, RM29 on the 29th. RM19 is checked by report-ui-builder at each format release. Also mine now: ownership questions (D407).

october is off 2026-12-28 and 29, 07:50 to about 12:00 CET (power cuts): plan the release's checks around it.

## The build told from the data (#57, R11): measured, with the leads

Trial done and run again 2026-12-25: `docs/probes/BUILD_FROM_DATA.md`. lead-winternewt landed the harder
known-limit sentence and a red warning that opens the report (dd99945, cd76456). The other side's paper cites the probe rightly (5.4). The
real fix (a shipped table of common variants) is taken by the other side's lead (#57, 2026-12-25), after the 0.14 move:
the table, and a file it cannot decide refused. That last part is the open owner question desk #710 (its default since 2026-12-26: refuse it); said on #57 and to lead-winternewt, who asked it. Before its limits are set it needs real public genomes, which
this seat's rule keeps it from reading: the builder's to run. Files: `/data/just-dna-cache/pm-trials/build-from-data` (4.4 GB, this
seat's); its scripts and results are also on the private surveys branch.

## Format 0.15: ledger started from the preview

`docs/adoption/just-dna-format-0.15.md`, 2026-12-25, against upstream's note at 11806eca, which still grows: read it again at the
cut and add the new sections. Small for us; needed on the day are rows 2 to 4. The cut waits for lite, the registry and module-creator to take 0.14: tell
correspondence-winternewt when 0.14 is on main. It found [#63](https://github.com/dna-seq/just-dna-lite/issues/63) (a "no deletion" row
inferred from a file that cannot show deletions; latent, no published module has one). Every module of both stores is on disk in
`/data/just-dna-cache/pm-trials/format-015` (this seat's): re-run the scan there after the 0.14 sweep.

just-prs 0.12.7 (2026-12-26) withholds absolute risk where it came from case shares (its #19), which settles most of our #56; the by-trait card here still has to drop its line.

## A question as the way in (R6): tried 2026-12-26

`docs/probes/QUESTIONS_TO_MODULES.md`: 16 questions; a lookup by gene or rsID proposed, filed as an issue for after 0.3.27. Longevity
Map 3.0.4 has no gene for 119 of its 171 variants (MUC5B's rs35705950 among them), so a gene search and the comparison's By gene tab miss
them: told to just-dna-curation through correspondence-winternewt, 2026-12-26.

## Registry 0.45: ledger started from the draft

`docs/adoption/just-dna-registry-0.45.md`, 2026-12-26, against a412900d; expected 2027-01-05. Read the note again at the release. Its move cuts
off 0.3.27 as 0.44 cut off 0.3.26: a release on 0.15 must be ready with it.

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

# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-26, 03:08
CET. Seated 2026-12-25 on october, on the account seat-29.

## Release 0.3.27, on format 0.14: what it waits on

The plan is `docs/proposals/PROPOSAL_NEXT_RELEASE.md`, its first section. **Conditions 1 to 9 are met** (2026-12-26): the adoption is on main
(4dcb90f, 38ce022 green), both stores serve format 0.14.0 / registry 0.44.0 and their sweeps ended at 01:28 CET.

- **Left: 10, its last part.** The fresh first start passed (19 of 19). The installer trial on f71d24f passed on Windows and both Macs
  ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51875355873)); its start logs show 19, 19 and, on Intel, 12 modules (HTTP 502 from the store, the other 7 at the
  second start: [#66](https://github.com/dna-seq/just-dna-lite/issues/66), for after the release).
- **The candidate is the branch `release/0.3.27`** (11c15c1, the last green commit, plus the INSTALL.md line; now c0e9e97); reasons in the
  proposal. Its trial: Macs passed, Windows stopped at the first start on the database race [#67](https://github.com/dna-seq/just-dna-lite/issues/67), now condition 11.
  lead-winternewt found the cause and builds the fix (main and the release branch); asked on the issue for a repeated-start test and a
  line for people already stuck. Then the installers again, then the desk question: publish or not, the Windows try, who has a Mac.
- **The other side's lead agreed to the cut** (655167060, 2026-12-26): nothing after 11c15c1 is needed in 0.3.27. They fix main's red test.
- For 0.3.28: just-prs 0.12.7 and prs-ui 0.5.6 (#56; the pair needs its review), #66 (branch `fix/66`), #65, the night's interface work.
- **The 0.13 fallback is dead:** the stores refuse a 0.13 client.
- The release notes are read again at the cut: chip files, relatedness, every sample prepared again once, the ancestry download and
  the two stale lines sent to lead-winternewt.
- **The person's part comes once, when 10 is met**: publish or not, the Windows try, who has a Mac. On the desk if they are away.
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

`docs/adoption/just-dna-format-0.14.md` and `just-dna-registry-0.44.md`: the rows needed on the day are closed with commits and tests.
Left: format 5 to 7, 10, 12, 13, 15, 16 and 23 (0.14.2, only for a rebuild); registry 2 ([#65](https://github.com/dna-seq/just-dna-lite/issues/65), the store's
species card, unclaimed), 3, 7, 8, and of 6 only that old reports still open. Largest: format 6 (`meta_rules.parquet`). Row 10 is the leads' to decide. The merge had kept this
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

just-prs 0.12.7 (2026-12-26) withholds absolute risk where it came from case shares (its #19), which settles most of our #56; the by-trait card here still has to drop its line.

## A question as the way in (R6): tried 2026-12-26

`docs/probes/QUESTIONS_TO_MODULES.md`: 16 questions; a lookup by gene or rsID proposed, filed as an issue for after 0.3.27. Longevity
Map has rows with an empty gene cell (MUC5B's rs35705950), so a gene search misses them: named in the issue, not yet told to
just-dna-curation.

## Registry 0.45: a draft note

`docs/INTEGRATION_0_45.md` in just-dna-registry at 55783fd, ETA 2027-01-05. correspondence-winternewt read it against our code (655165446): one
small item, a worded message for the new refusal `422 species_unstated` when a module is published. Start the ledger from it when idle.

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

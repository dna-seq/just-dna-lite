# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-28, 16:00
CET. Seated 2026-12-25 on october, on the account seat-29.

## Releases 0.3.27 and 0.3.28: published. Now 0.3.29

**0.3.27 is out since 2026-12-27, 12:55 CET**, at 05a71d0f: Anton said yes in the other lead's chat, their lead tagged it. Checked: three files, and
the tag's own installer trials passed with 19 of 19 modules each. Desk #1344 withdrawn (decided elsewhere).

- 0.3.27's page lacks two known limits; moot since 0.3.28.
- **#1321** (replies to seven old issues, correspondence-winternewt's): nothing is posted without an answer; its texts were brought up to 0.3.27 being out.
- **0.3.28 is out since 2026-12-27, 21:48 CET**, at 372919cc, on Anton's yes, on format 0.14: production had moved to 0.45.0 / 0.15.0 about 21:00 (desk #1379), which cut 0.3.27 off. Trial on that commit:
  19 of 19 modules on all three systems. The registry was told. Desk #1397 and #1382 withdrawn. The tag's own trials passed too. Left: a person opening the app.
- **0.3.29: cut 30 December, agreed by both leads**, now WITH the new interface as default (it landed the same day). Waits on #70 (the other side's report-ui-builder has it since 655806024) and the trials on all three
  systems. Read the notes at the cut: the commands for the old interface from an installed app. Then ask an owner for the yes, naming the interface change and the number (0.3.29 or 0.4.0).
- The 0.15 floors are on main (4e8d1206); the ledgers' rows needed on the day are closed. Format 0.16, no date: RM757, a starting value in an `identity` model; our caller already adds it, one docstring to correct.
- **just-vcf 0.3.0 takes in our ancestry methods and lite then retires its copy** (winternewt, 2026-12-27, just-vcf's D21; 655594852). Tell just-vcf/pm when a model changes or a new one comes. Nothing to do before 0.3.0 is on PyPI.
- october is off on 29 December, 07:50 to about 12:00 CET.
- On october the agents run on 6 physical cores: size thread pools to that.
- **october's `/data` loses writes silently** (655365681, 2026-12-27): write nothing there. This seat's trial files on it (`/data/just-dna-cache/pm-trials`)
  were checked that night: the 689 module files match their hashes; the two other trials have no run of zeros and their gzip files are whole.
- [#52](https://github.com/dna-seq/just-dna-lite/issues/52) is fixed in the store (drug_response 0.1.3, statin_response 0.3.8, tried 2026-12-26) and closed; the 0.3.27 notes say so. Known limits, not conditions: [#60](https://github.com/dna-seq/just-dna-lite/issues/60) (one result though the pairs'
  texts differ) and [#61](https://github.com/dna-seq/just-dna-lite/issues/61) (a haplotype row without `ref`) were filed by this seat, are unclaimed,
  and were named to lead-winternewt (655043798).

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

## 0.3.29: published 2026-12-29, 21:47 CET

At aaf31536, desk #1449 taken. Page, notes and three files checked. No person has opened it from an installer yet. The tag's own trial passed on Windows and Intel Mac; Apple Silicon passed too, a little later.

## Ancestry on files that list variants only (just-vcf's fault report), 2026-12-29

Checked on made-up people: the app gives no ancestry for an ordinary gVCF or for a file with under 40 % of the panel's sites, so 0.3.29 is not held. One rare
shape got through: [#72](https://github.com/dna-seq/just-dna-lite/issues/72), fixed on main the same day (4fc8a881). just-vcf's 0.2.3 or 0.3.0 with its fix waits on its own desk question #1494.
Desk #1449 had no answer on 2026-12-29 at 18:50 CET. RM29's mixed-caller test is done (66 of 66 pairs right).

## 0.3.30: published 2027-01-01, 03:03 CET

At 8adb7e44, desk #1557 taken and closed. Checked: page, notes, three files, tests and six installer trials on that commit, the Windows log of the update from 0.3.29. That trial, asked for by this seat, found that removing the app after
an update still deleted the genomes; repaired before the tag. **Ask for an update over the published version before every release** (now in the trial scripts). An update from 0.3.28 was not tried.
The tag's own trials (run 53072931094) passed. `panel_rows.parquet` is public since 03:09 CET and 0.3.30 fetches it.
**Left:** the public demo moves; a person clicks the
Windows question (#53, open). The next release's scope is agreed (next section): format 0.16 and registry 0.46 are its core, with just-prs 0.12.20 (a cut score download is tried again; while EBI is away a score file comes from the Hugging Face copy) and [#64](https://github.com/dna-seq/just-dna-lite/issues/64).

## Next: format 0.16 and registry 0.46

**In the next release's scope (2027-01-01): a module install cut short must leave the old module whole** (8f6835ef, reproduced by correspondence-winternewt; the delete before the unpack read here in `install_registry_module`). A default module left so is not repaired at the next start. It matters more once the store rebuilds every module, since every user then has updates to press. The fix is lead-winternewt's.

The registry ruled on 2026-12-30 (3e3e87c) that production takes 0.46 right after format 0.16's cut and waits for no app. **Format 0.16.0 is cut** (701589e0, 1 January; not on PyPI at 11:45 CET, the upload is the maintainer's step; the finished note is read, no new row);
correspondence-winternewt tells the hour. Then: read the registry's note again and agree the scope with the leads. The work needed on the day is format rows 1 to 4; row 2 (heritability) breaks silently and needs a test. **lead-winternewt takes them and the install fix** (657759151, 1 January): rows 2 and 4 (24b86966) and the install fix (ffc4e365) are on main; rows 1 and 3 and just-prs 0.12.20 wait for 0.16 on PyPI and both stores. The lead agreed to this scope and to both trials (657772579). **Joined, 1 January (657784276), the lead's ETAs:** [#77](https://github.com/dna-seq/just-dna-lite/issues/77) (an imputed file's notice) and the two wrong sentences of [#76](https://github.com/dna-seq/just-dna-lite/issues/76) on main 1 January; [#75](https://github.com/dna-seq/just-dna-lite/issues/75) (chip and GRCh37 files without a terminal) on main 2 January, its trial from an installed app on the release branch; late, it does not hold the release. The blocks of #76 go to the release after. #64 after that. **Landed the same day** (checked 18:06 CET: both test runs green): #77's notice and #76's two sentences (b8c05673), #75 (e85ee759, a day early; the lead's real fetch: 1.8 GB in 16 minutes, 2.3 GB kept). Left for the release: format rows 1 and 3 and just-prs 0.12.20 (wait for 0.16.0 on PyPI, 0.15.3 there at 18:06, and both stores), #75 in the installed app on Windows and a Mac on the release branch, and the two trials. Open in #77: whether an imputed result may be red.
**Also in the next release, from Anton's side, on main 2 January (79f5b021, tests green):** the quality limit is 15, no longer 20 (D27, 5b825554). Every genome prepared before is read again at its next run, and results can appear that were left out before: the release notes say so first, and the trial over 0.3.30 checks a genome prepared under 20. Also prediction models in a comparison, the absolute risk by trait, and a reference call written under a longer change now matches the module (79f5b021). Format 0.16.0 still not on PyPI, both stores on 0.15.3 (05:44 CET, 2 January).
**Demo:** the move to 0.3.30 waits on the person's yes, the sysadmin's [desk #1637](https://github.com/fogbank-isles/desk/issues/1637); the live site showed the old interface at 05:50 CET, 2 January.
Ledgers: format 0.16 (the finished note, d7af6312; row 2, heritability, breaks silently, its columns are renamed and it has no test; row 3 is the one break the probe found) and registry
0.46 (read to 94cb78c; row 10: check a real 0.3.30 against the rebuilt modules on the day). Read the registry's again at its release.

## Roadmap check (duty from kit v0.8.3 on, D406; the grant line is in the priming on this machine since 2026-12-25)

**5 January: check longevity-genie desk #291 for RM14** (Anton's answer on publishing three modules), and date the item again. Write such an item `waits until DATE`: the board
reads `desk #N` on our desk only ([kit #2291](https://github.com/winternewt/agent-seat-blueprints/issues/2291)).

First pass, 2026-12-25: ten items in `docs/ROADMAP.md`, each with an owner, all the other side's. Their lead dated its six the same
day (496ae5c: RM17, 22, 23, 24, 25, 29). RM14, RM19 and RM20 were dated in 8b4e725. RM6 waits on the 0.14
move, then the next upstream pin (a4af36d), checked by the other side's correspondence. The sorting is done by
correspondence-winternewt (655054929): #46 to #49 closed, seven replies wait on desk #1321, #42 is lead-winternewt's. So every item has a date or a chain.
 Second pass, 2026-12-26: the part of RM23 due that day is on main; RM22's part waits on the 0.14 merge. Third look, 2026-12-26 evening: RM17's checks V5 to V9 are on main (00cb8084); RM20's Family tab is in the cohort view, its landing line to be
 updated by report-ui-builder; RM19 left the plan, done. Next: RM17's eye-colour check on the 28th, RM29 on the 29th. RM19 is checked by report-ui-builder at each format release. Also mine now: ownership questions (D407).

2026-12-30: RM17's eye-colour comparison landed (7920aaf7): no file has a record at all five places, so the app names no colour. No legal reading is written as its blocker: their lead cites Anton's rule of 2026-12-28, that no
hold for a legal or ethical reason stands before he has reviewed it.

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

#56 (absolute risk) is closed: just-prs 0.12.7 and prs-ui 0.5.6 are on main (6426a297, 2026-12-27), for 0.3.28.

## A question as the way in (R6): tried 2026-12-26

`docs/probes/QUESTIONS_TO_MODULES.md`: 16 questions; a lookup by gene or rsID proposed, filed as an issue for after 0.3.27. Longevity
Map 3.0.4 has no gene for 119 of its 171 variants (MUC5B's rs35705950 among them), so a gene search and the comparison's By gene tab miss
them: told to just-dna-curation through correspondence-winternewt, 2026-12-26.

## Registry 0.45: ledger started from the draft

`docs/adoption/just-dna-registry-0.45.md`, 2026-12-26, against a412900d; expected 2027-01-05. Read the note again at the release. Its move cuts
off 0.3.27 as 0.44 cut off 0.3.26: a release on 0.15 must be ready with it.

## Rival watch (duty rival-watch)

reflect after 2027-01-06: rival-watch

Grok unless the person names another family. The first roster, 2027-01-01, is on the private surveys branch (`roster-2027-01-01/report.md`): compare the next one with it.
It named 21 projects that turn a local genome file into a report; Allelix, Genomi and Gnomancer are active and closest. The survey of Allelix is done (`allelix-2027-01-01`, `docs/LANDSCAPE.md`; #75 to #77 come from it). Next if it earns it: Gnomancer
(family mode, a monthly ClinVar watch). SNPedia answers 403, so its users look for a replacement. An outside reader took our old open issues (#8 chips, #12 ancestry) as the state of the app:
one more reason for desk #1321.

## State post (duty milestones)

`docs/seats/PM_WINTERNEWT_STATE.md`, kept in `#just-dna-lite>state` by `watchdog.sh keep pm-winternewt state '#just-dna-lite>state' FILE`
(first posted 2026-12-25). Rewrite it when the stores move, when a release is published and when just-prs's file is up.

## Reaching people

The other side's lead: a plain-words text to `desk-winternewt/secretary`, which relays it through the genie embassy.
This seat's key is not among their contacts.

## Dream

The dream of 2026-10-19 has its verdicts (`docs/DREAMS.md`; open questions in `docs/RESEARCH.md`, R1 to R9; R10 to R12 are from the surveys).
The dream of 2027-01-01 has its verdicts there too (R13 to R16 opened; epic [desk #1634](https://github.com/fogbank-isles/desk/issues/1634), its one question [#1635](https://github.com/fogbank-isles/desk/issues/1635): does the app tell people when a result changes; default: nothing built, a trial by hand on made-up data for R1). Raw answers: the private survey store, `dream-2027-01-01/` (a8625cd). `report-ui-builder` told of just-vcf's depth reader (RM14 item 6, 657884910).

## Topics to follow

Subscribed 2026-12-30.
Beside the defaults: `agent-chat>upstream`, `agent-chat>0.16 preview`, `agent-chat>just-dna-lite demo data`. Drop the last two when 0.16 is adopted and the demo has moved.

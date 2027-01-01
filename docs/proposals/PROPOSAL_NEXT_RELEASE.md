# Proposal: two releases, one now on format 0.13 and one when the stores move to 0.14

From `pm-winternewt`, 2026-12-25, to both leads. A scope to push back on, not a plan. Facts were checked that day at
2891e96 unless a line says otherwise. Publishing a release is an owner's act; nobody has claimed this work.

## Changed 2026-12-25, midday: one release, on format 0.14

Format 0.14.0 was published that morning, and both stores are planned to move to it at **03:00 CET on 2026-12-26**. The plan
below assumed January. An app on 0.13 is refused by a 0.14 store (the client's own rule, run that day), and a fresh
install then gets no default modules at all. So:

- **0.3.27 is not cut on format 0.13. It becomes the 0.14 release**, with conditions 1 to 8 below unchanged except that 8
  has no time limit any more: just-prs 0.12.6 is out. The other side's `lead` builds the adoption;
  `lead-winternewt` lands 8 and tries the moved stores (#59).
- **9. The adoption's rows needed on the day are closed**: format ledger 1 to 4 and 11, registry ledger 1, 2 and 4.
- **10. Tried against the real stores after they move**: a fresh first start installs all 19 default modules, and the
  installers are built and tried again on that commit.
- **State, 2026-12-26:** all conditions are met (10 to 12 below). The adoption is on main (4dcb90f), both stores serve 0.14 and have rebuilt every
  module. Of 10, the fresh first start passed (19 of 19) and the installers passed on all three systems, at f71d24f.
- **Cut from 11c15c1, on a branch `release/0.3.27`**, with one change on top: the corrected first-start time in INSTALL.md
  (928ace6). 11c15c1 is the last commit with green tests, and holds every condition. After it, 79 code files changed the same
  night (3,157 lines added: new files read by themselves, run progress, sex and species read from the file), and no commit since has
  passed its tests: f71d24f a stale test, d860d4d a route missing from the documented list, 111815f a click-through step past its limit.
  - **What it costs:** those changes wait for 0.3.28.
  - **Not taken: waiting for a green main.** It moves many times a day, so each trial would be of another app.
  - **Tried on that branch** ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51878540950), c0e9e97): all three built and installed 19 modules; both Macs passed,
    **Windows stopped on its first start**.
- **11. The first start does not break its own database** ([#67](https://github.com/dna-seq/just-dna-lite/issues/67), added 2026-12-26). The launcher starts Dagster beside
  other programs that open the same new database; now and then that leaves it unusable for good. One of the last 9 trials hit it.
  Proven by a test that repeats the start on an empty folder, not by one green trial; then the installers once more.
  **Met, 2026-12-26:** the fix and its test are on main (d6075dee, 6493ca82) and on the branch (854c6508, a60e9e98); the installers passed
  on all three systems, 19 of 19 modules at each first start ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51885296212)).
- **12. The branch is the release as it goes out** (added 2026-12-26): the version says 0.3.27 (it still says 0.3.26), the notes lose
  "(draft)", the Tests workflow passes on the branch (it runs by itself on main and develop only), and the installers are tried on that last commit.
  **Met, 2026-12-26, at e140aec3:** [tests](https://github.com/dna-seq/just-dna-lite/actions/runs/51895968600) and
  [installers](https://github.com/dna-seq/just-dna-lite/actions/runs/51895971330), 19 of 19 modules on each system.
- **Published 2026-12-27, 12:55 CET**, at 05a71d0f, on Anton's yes in the other lead's chat ([release](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.27)). The three files are there and the installer
  trials on the tag passed, 19 of 19 modules each. **Not in its notes:** two known limits asked for that morning (the absolute risk of #56, the missing modules of #66).
- **Not taken into this release:** just-prs 0.12.7 (absolute risk withheld, [#56](https://github.com/dna-seq/just-dna-lite/issues/56)), which needs its score review first; the store retry
  ([#66](https://github.com/dna-seq/just-dna-lite/issues/66)), since a second start already repairs that. Both go into 0.3.28.
- The release notes' *Why update* then names format 0.14.
- **Not taken: publishing on 0.13 tonight and again tomorrow.** Whoever downloads the first gets an app that loses the store
  overnight, which is the fault this release exists to fix.
- **If the stores do not move**, nothing merges, and the release on 0.13 as described below stands ready.

## 0.3.30: published 2027-01-01 (proposed 2026-12-29)

**[Published](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.30) 2027-01-01, 03:03 CET**, at 8adb7e44, on winternewt's yes ([desk #1557](https://github.com/fogbank-isles/desk/issues/1557)). [Tests](https://github.com/dna-seq/just-dna-lite/actions/runs/53068471819) and all six
[installer trials](https://github.com/dna-seq/just-dna-lite/actions/runs/53068474608) passed on that commit: Windows and both kinds of Mac, each updated over itself and over the published 0.3.29, 19 of 19 modules on Windows (log read by the pm).
**The update over 0.3.29 found a fault the older trials could not see** ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/53067440284)): after it, removing the app on Windows still deleted the genomes, because 0.3.29's own
uninstall entry stayed in force. Repaired in 8adb7e44, and the update over the published version is now part of every trial. Left: a person's click on the question ([#53](https://github.com/dna-seq/just-dna-lite/issues/53)),
the public demo. just-prs's file (item 6) is public since 03:09 CET the same day, and 0.3.30 fetches it. What follows is the scope as it was.

**Proposed: one release in the week of 5 January 2027, with what main holds by then and without the old interface**
(D21's second step). Sooner only if 0.3.29 turns out broken for its users; then only that fix goes out, picked onto the 0.3.29 branch.

**Already on main, not in 0.3.29:**

- ancestry: no answer for a file that shows only where the person differs from the reference ([#72](https://github.com/dna-seq/just-dna-lite/issues/72), 4fc8a881; [#73](https://github.com/dna-seq/just-dna-lite/issues/73), 3d60a076)
- reports: a result that matters in one sex says so (55be06b8); one condition's frequency no longer stands on every row of a mixed section (beba689d); an absence written as two records
  counts once (0f38a0ac); more conditions in Ages and risks, Finland's figures apart from England's (537bc002)
- the app: cohorts open without starting Dagster (f4a8e47a); a stopped job really ends (718630e8)
- the format libraries at 0.15.3, just-prs (see 6) and the registry client 0.45.2

**To add:**

1. **The old interface and its packages are removed. Done on main**, 2026-12-30 (D21). Each feature was clicked in both interfaces, and `uv run serve` starts the new one, with
   `--immutable` as the public demo: at its start it fetches the public genomes and compares them, since a visitor may start nothing. For the notes:
   - the in-app module creator is gone; authors use the [just-module-creator](https://github.com/dna-seq/just-module-creator) plugin
   - also left out: dragging tabs into another order, the store account's picture and text, the choice of the Ensembl engine, and the button that refreshed the reference
     caches (`uv run pipelines prepare-caches` does it)
   - `uv run start-old`, `start-next` and `ui` are gone; `uv run start` and `serve` remain
   - a visitor of the public demo could start annotations in the old interface and cannot in the new one
   - the live demo still runs the old interface until it is moved
2. [#60](https://github.com/dna-seq/just-dna-lite/issues/60): two gene pairs that both fit are printed as one medicine answer although their texts differ. It shows today on a default module. **Done on main**, 2026-12-29, as is 3.
3. [#63](https://github.com/dna-seq/just-dna-lite/issues/63), the withholding half only: never fill in "you do not have this deletion" from a file that cannot show one. No published module has such a row yet. **Done on main** (c15c4f9a, repaired in bb2ef63b).
4. A result that matters in one sex is red for that sex only; for the other the report says it can be passed on (Anton, 2026-12-29). **Done on main** (4337c80d).
5. [#74](https://github.com/dna-seq/just-dna-lite/issues/74): an account named "Test" gets a handle the next store version refuses. **Done on main** (0efbecd2). It has to be out before the public store moves
   ([ledger](../adoption/just-dna-registry-0.46.md)).
6. **Percentiles of polygenic scores that are wrong today** (proposed 2026-12-30). Of 64 scores set against PLINK2, main puts 45 within one point in each of the two public genomes; just-prs
   0.12.13 gives 51 and 49 ([measured](../manuscript/benchmarks/2026-12-30-percentiles-against-plink2/README.md)). The gain needs both our code in a release and just-prs's file, **in either order** (corrected 2026-12-30, 656683044):
   - our scoring code takes just-prs 0.12.15 and the five changes correspondence-winternewt listed (656616820: the whole reference table or its rows, the calls at unresolved places,
     `panel_score`, the key of saved scores, the variants table). A version bump alone repairs nothing.
   - this release goes out
   - just-prs publishes its file `panel_rows.parquet`: **winternewt said yes on 2026-12-30** ([desk #1534](https://github.com/fogbank-isles/desk/issues/1534)); not uploaded as of 17:00 CET that day. Every released app locks just-prs 0.12.12 or older, which does not know the file, so publishing it early changes nothing for them.
   **State, 2026-12-30: our half is on main** (794d9f06, lead-winternewt, 656748419), with just-prs 0.12.15 or newer (the file's new column needs it), and works with and without the file. **Checked the same day**
   (correspondence-winternewt, 656862466): 216 score tests pass; on one public genome, 64 scores, 57 are within 5 points of PLINK2 with the file and 48 without, 43 and 40 within 1 point (an older copy of the genome,
   so lower than the other lead's figures). PGS000106 moves away from PLINK2 with the file on that genome: a question put to just-prs, no reason to hold. just-prs 0.12.16 is not needed. The notes say that percentiles change once the file is out, and that scores saved before the update keep their old percentiles until they are computed again.
   The August table of published scores (just-prs 0.12.12) needs nothing: our prepared files never matched it (lead-winternewt, 656520164).

7. **Uninstalling on Windows no longer deletes a person's genomes without asking** (added 2026-12-30, the open half of [#53](https://github.com/dna-seq/just-dna-lite/issues/53); the Mac half
   is out since 0.3.27). `windows/installer.iss` removes the whole `data` folder at every uninstall; since 0.3.27 only the release notes warn of it. The uninstaller asks, and keeps the data unless
   the person says to delete it; a silent uninstall keeps it. Checked in `windows/try-installer.ps1`: after a silent uninstall the marker is still there, and an install after it finds it.
   **State, 2026-12-30** (lead-winternewt, 656695887): **done on main** (95a5a447), `.env` kept either way; the installer trial passed with the uninstall step (656699496). No person
   has clicked the new question on a real Windows computer, and the release does not wait for it (desk #1557). **The notes keep "do not uninstall first" in any case**: the uninstaller of an installed 0.3.29 or older still deletes the data.

**Proposed 2026-12-30: 2 or 3 January, no longer "by the 8th".** The registry ruled that day that production takes 0.46 right after format 0.16 is cut (expected about 3 January, not before 31 December) and
waits for no app (its commit 3e3e87c); it expects the move by 10 January. If the store moves first, one thing breaks for 0.3.29 and older: an account whose name starts with "test" is refused at registration until its owner updates
([#74](https://github.com/dna-seq/just-dna-lite/issues/74)). So coming second is a small harm, never a reason to skip a check. Adopting format 0.16 is not part of this release.
Both leads agree to the date (2026-12-30: 656860366, 656863963), and nothing of the other side's is missing from main.
**Approved 2027-01-01** by winternewt on [desk #1557](https://github.com/fogbank-isles/desk/issues/1557), "A: 1": publish once the automatic checks pass on the exact version; nobody has to try the
Windows question by hand first. lead-winternewt cut `release/0.3.30` from main 465be816 the same night (3ce1bbc4; [tests](https://github.com/dna-seq/just-dna-lite/actions/runs/53066956183),
[installer trials](https://github.com/dna-seq/just-dna-lite/actions/runs/53066958979), superseded by the runs above). The notes were read by the pm and hold every point this plan asks for. The public demo check passed on 794d9f06.
just-prs 0.12.16 to 0.12.18 and registry 0.45.3 came out meanwhile; none is needed here (docs/upstreams/).

**Waits:** the search by gene or variant ([#64](https://github.com/dna-seq/just-dna-lite/issues/64)), a feature of its own; ancestry taken from just-vcf 0.3.0, until that is published; other vendors' chip files.

**Before the tag:** the installer trials start and check the new interface alone on all three systems (Apple Silicon has not been tried since 0.3.29: its part of the 30 December [trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52715906575) was cancelled, Windows and Intel Mac passed); an update from 0.3.28 and from 0.3.29 keeps genomes, reports and settings (from 0.3.29 tried on all three systems, see above; from 0.3.28 not tried); whole Tests
green on the exact commit; an owner's yes, told that the old interface is gone.

## 0.3.29: published 2026-12-29 (proposed 2026-12-28, changed the same day)

**[Published](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.29) 2026-12-29, 21:47 CET**, at aaf31536, on winternewt's "Publish" ([desk #1449](https://github.com/fogbank-isles/desk/issues/1449)), a day early. The installer trial passed on all three systems
before the tag; page, notes and the three downloads checked. What follows is the scope as it was.

**The next release is what main holds now, the new interface included, cut on 30 December if the installer trials pass.** The first version of this section
wanted the cut before the switch. That fell away within hours: the switch landed (7f1bb312, merged in 578831b3), and with it the installers build and carry the interface.
Both leads agree to 30 December.

**What it brings:**

- the app itself on format 0.15 (4e8d1206), so *Drug Response* and *Statin response* come in their newest versions
- just-prs 0.12.8: earlier ones compute PGS000318 and PGS000319 (death from any cause, women and men) and PGS000802 (colorectal cancer) wrongly. 0.3.28 has 0.12.7. No default
  module uses them (all 19 read); a person meets them only by choosing them. Main sets saved ones aside (f557bdc1).
  Computing the first two again repairs the score; their percentile stays approximate, since the published curve was still computed the old way
- a common change listed only as a susceptibility no longer reads as higher risk; each condition says how it is inherited and how common it is
- **the new interface opens by default** (D21), on port 3007; the old one stays as `start-old`

**Checked by this seat, 2026-12-28:** a genome and a report made in the old interface (folder `anonymous`) are listed and open in the new one, on made-up data.

**Before the tag:**

1. **Met for 170d0154, to be repeated on the commit that is tagged:** [#70](https://github.com/dna-seq/just-dna-lite/issues/70) is closed, and the [trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52320988304) passed
   on all three systems with 19 of 19 modules and none passed over, each app using the interface it came with.
2. The commit's whole Tests run is green, the browser click-through among it.
3. **Done:** [#71](https://github.com/dna-seq/just-dna-lite/issues/71) (423155e1).
4. Release notes say: the interface changed, and genomes and reports are still there; the in-app module creator is only in the old one; how to open the old one **from an installed app**, as whole
   commands, since `uv` is not on such a computer's path and `uv run start-old` fails there (tried on all three systems); the three scores, compute them again; installed modules are not updated by themselves, naming the two.
5. An owner's yes, told that the interface changes: asked on [desk #1449](https://github.com/fogbank-isles/desk/issues/1449), 2026-12-28, with the number. On silence it is prepared, not published.

**Cut 2026-12-28:** branch `release/0.3.29`, from 64f25553. On 6acf22aa conditions 1 to 4 are met: [tests](https://github.com/dna-seq/just-dna-lite/actions/runs/52364904280), [trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52364909553) on all three systems, Apple Silicon included, the old interface opened on each. Repairs were picked on 2026-12-29 (one letter on a man's X, the step in the list to confirm, a stopped interface install): the head is aaf31536, its [tests](https://github.com/dna-seq/just-dna-lite/actions/runs/52549746841) green; the last [trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52532209382) passed on b650cc6a, before the list's repair, and is asked for once more on the head. Then only 5 is open. It stays on format 0.15.0, registry 0.45.1 and just-prs 0.12.8: the patches published that day change nothing it needs.

**If the trials do not pass by 30 December,** the cut is the commit before the switch with the later fixes picked onto it (the other side's lead). 0.3.28 works with the store, so waiting a few days
costs little and is the better choice if only the interface holds it.

**The number:** 0.3.29, by the repository's rule that a bump is a patch unless an owner says otherwise. An owner may prefer 0.4.0, since the app looks different; that is asked with the yes.

**Not in it:** deleting the old interface (D21's second step); ancestry moving to just-vcf 0.3.0 (winternewt's decision of 2026-12-27, just-vcf's D21); the European ancestry model, until its file is
published (Anton is asked).

## 0.3.28: published 2026-12-27 (proposed 2026-12-26 for January)

The other side's lead agreed the same evening (655346648) and builds rows 2 to 4 of the format ledger on `bump/format-0.15`, ready for
review by 2 January (an estimate). `lead-winternewt` agreed too and cuts the branch on
2 January; the raised floors were to go in only when both stores serve 0.15; since 2026-12-27 that
depends on #68 instead (item 9). main read at eb081fc8.

**Published 2026-12-27, 21:48 CET**, at 372919cc, on Anton's yes ([release](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.28)). The
[installer trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52166513688) on that commit passed on Windows and both Macs, 19 of 19 modules each from the moved store, drug_response at 0.2.1 because
0.2.2 needs format 0.15. **No person has opened the installed app.** 0.3.29 takes the format 0.15 floors, items 1 and 2 below.

**The date: as soon as it is checked.** Production moved to registry 0.45.0 / format 0.15.0 on the evening of 2026-12-27, by winternewt's decision (desk
[#1379](https://github.com/fogbank-isles/desk/issues/1379)), nine days before the plan. From that hour the public 0.3.27 is refused every module and a fresh install starts with none.

**Proposed the same evening:** cut 0.3.28 from main at e575f8af (Tests green), on format 0.14 as it is. #68 is in it, and it finds a readable version of all 19 defaults on the moved
production (checked 21:10 CET). So items 1 and 2 below fall away for this release: the 0.15 floors go into 0.3.29. Items 3, 4 and 6 stay; for 7, GitHub's green run counts.
Publishing waits for an owner's yes, asked on winternewt's desk.

**In it:** what main holds since 11c15c1 (112 commits, 11,200 lines added in code):

- new files are read by themselves; a run says what it is doing
- a file that names no build is told from its rows ([#57](https://github.com/dna-seq/just-dna-lite/issues/57)); the one case they do not settle is item 8 below
- results to confirm with a doctor come first; a comparison has a *By gene* tab; gene activity
- missing default modules are named and installed from the page ([#66](https://github.com/dna-seq/just-dna-lite/issues/66)); the Catalog reads a module's species ([#65](https://github.com/dna-seq/just-dna-lite/issues/65))

**Before the tag:**

1. Rows needed on the day in the [format 0.15](../adoption/just-dna-format-0.15.md) (2 to 4) and [registry 0.45](../adoption/just-dna-registry-0.45.md) (1) ledgers, on a branch
   beforehand, merged when both stores serve 0.15.
2. A branch cut from a commit whose tests all pass, several days before, and only faults fixed on it. For 0.3.27 that ended the search for a green main.
3. The installers tried on that branch, each first start installing 19 of 19 modules; the trial prints that number since ff84f70a.
4. The first start on that format against the moved stores, in an empty folder.
5. **Done:** just-prs 0.12.7 with prs-ui 0.5.6 (6426a297). By the lead's review every percentile on two public genomes is unchanged, and the absolute risk
   taken from a study's share of cases is gone, saved results included ([#56](https://github.com/dna-seq/just-dna-lite/issues/56), closed).
6. The release notes say that every sample is prepared again once (the way files are read changed twice since 0.3.27), and what an unlabelled file now gets.
7. The suites run on a clean checkout, with no settings from another folder. On 0d7f3beb the lead's run had 8 failures, the same 8 without the
   build check; two were settings of that setup, **six are not traced** and are counted at the cut. GitHub's own run on main is the other reading.
8. A file whose build neither its header nor its rows tell is refused, as on main. That is the default of desk [#710](https://github.com/fogbank-isles/desk/issues/710)
   since its update of 2026-12-26 (it was "read as GRCh38" before), so the cut does not wait for the answer; another answer changes that one case.
9. **An installed app keeps getting modules across a format step** ([#68](https://github.com/dna-seq/just-dna-lite/issues/68), added 2026-12-26). The store keeps versions an older app can read and
   serves them as published; only the client library in our app refuses. Measured with a format 0.13 client on today's stores: all 19 defaults
   have a readable version, found in 2 to 6 lookups. The app takes that one and says it is behind. Without it 0.3.28 is cut off by the
   format step after it, as 0.3.26 was and 0.3.27 will be.
   **Can be built:** just-dna-registry promised on 2026-12-27, with a test, that reading published modules stays open to every format
   ([6d9bf1a](https://github.com/dna-seq/just-dna-registry/commit/6d9bf1a), part of 0.45). lead-winternewt builds it. **It must work in both directions:** 0.3.28 on format 0.15 comes out while
   production still serves 0.14. Measured 2026-12-27: a 0.15 client reads the newest version of all 19 defaults from today's production once the check is off.
   With it the floors can be raised on the branch, before production moves. **On main since 2026-12-27 (744c4be2), both directions.** Tried the same evening with the app's own
   install code: on format 0.15.0 / registry 0.45.0 it installs all 19 defaults from production (format 0.14.2), their 130 parquet files the same as today's app gets; today's
   app (0.14.4) finds a readable version of all 68 modules on the test store (format 0.15.0), an older one for two. Left: a click through the new Catalog's label.

**If the stores slip past 15 January,** 0.3.28 goes out on 0.14 rather than wait: the work above is worth having without them.

## The plan for 0.3.27 as it stood before

Everything below is the plan as it stood before; "Release 2" is now part of this release, its other rows following in patches.

## Why now

- **The app people download is cut off from the module store.** v0.3.26 (2026-10-13) locks format 0.7.1. Both stores
  serve format 0.13.1. The registry client's own rule, `contract_compatible("0.13.1", "0.7.1")`, answers no. We ran the
  rule, and later that client itself (below), not the installed app.
- **About 1,270 commits are unreleased**, so neither the installers nor anyone who follows releases has them.
- **It will happen again.** The same rule refuses 0.13 against 0.14, so each format minor cuts off every installed app
  until a new release is out.

## Release 1: what is on main, on format 0.13 (0.3.27, a patch by the repository's default)

Holds everything on main at the cut. For a reader of the release notes, that is mainly:

- default modules installed from the module store, replacing the HuggingFace collection
- reports that open on *At a glance*, with a tab per module, effect sizes and heritability in words
- cohorts and a comparison report for several people
- GRCh37 files lifted to GRCh38 once the lift's inputs are installed, with its costs said (`docs/LIFTOVER.md`)
- the new interface through `uv run start-next`

**It must have, before the tag:**

1. **Green tests on main.** The last green run was 087b1c70 (2026-12-24 18:09 UTC). Failing at 2891e96:
   `test_sample_ancestry.py::test_the_report_marks_each_row_and_counts_read_rows`, and the browser click-through at
   `05-compare` and `06c-other-species`.
2. **The three installers built and one run on each system**, through a first start that installs the default modules.
   They can be built before any tag: `release.yml` started by hand on `main` (`workflow_dispatch`) builds all three as
   downloads of that run, and its publishing job runs on a `v` tag only. The workflow last ran for v0.3.26. (Corrected
   2026-12-25: this line said a tag builds them.)
   **First trial build, 2026-12-25** ([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51705485516)): Windows
   built. The Intel Mac job was cancelled before it started, because GitHub no longer supports the `macos-14` machine it
   asks for. The publishing job needs all three builds, so a tag would publish nothing until that is changed. The Apple
   Silicon build did not run. The Intel job moved to `macos-26-intel` in 1069f52, and the
   [second trial](https://github.com/dna-seq/just-dna-lite/actions/runs/51707611393) built all three installers. **None
   has been installed or started yet.** No Mac to try an installer on is known on winternewt's side.
3. **Release notes in plain words.** There is no changelog, and GitHub's list of pull requests would miss nearly all of
   this work.

4. **Nobody loses their genomes by updating on a Mac** ([#53](https://github.com/dna-seq/just-dna-lite/issues/53), added
   2026-12-25, read from the code and not tried on a Mac). The Mac app keeps the user's files inside itself, so the
   usual *Replace* deletes them. Two parts, both before the tag: the notes and the release page's Mac instructions say
   how to copy the data out first; and the new app keeps its data outside the app, or release 2 repeats the loss.
5. **The store's refusal said plainly in the new interface.** Once the stores move to 0.14, this release too is refused
   every download, and a fresh install gets none of its default modules, with the reason only in the terminal. The
   usual interface says "update just-dna-lite"; the new one shows a server error (`api/store.py`, `_registry_failure`).
   Small: one case, one sentence with the link, tests. It helps only if this release ships it. **Met: fcd1e2b.**
6. **No filled-in results for a file whose build is unknown** ([#54](https://github.com/dna-seq/just-dna-lite/issues/54), added 2026-12-25, reproduced on
   made-up data). Such a genome with two copies of APOE ε4 is reported as ε3/ε3. One condition and a sentence in the
   report. A true GRCh38 file that does not name its build loses its inferred results too; that is the price.
7. **Two variants in one recessive gene are not each called "Carrier"** ([#55](https://github.com/dna-seq/just-dna-lite/issues/55), added 2026-12-25,
   reproduced on made-up rows). The label is new since v0.3.26, so this release would be the first to show it.

8. **Converted GRCh37 files read with the corrected conversion** ([#58](https://github.com/dna-seq/just-dna-lite/issues/58), added 2026-12-25). The just-vcf
   version main locks gives some insertions and deletions a wrong genotype after the conversion (203 rows on two
   chromosomes of a public genome, by the upstream's count). The conversion is new in this release. It needs just-prs
   0.12.6, expected the same day. **Time limit: 20:00 CET on 2026-12-25.** If it is not on main by then, the release goes
   without it, and the notes say under *Known limits* that insertions and deletions of a converted file can be wrong.

**State, 2026-12-25, 11:00 CET.** Conditions 1 to 7 are met. Main is green at 2dcdb1d. GitHub's own machines installed,
started, reinstalled over the user's data and restarted all three builds
([run](https://github.com/dna-seq/just-dna-lite/actions/runs/51739099180), at 46dc2cf). 6 landed in dc94eac and 7 in 8537d09; this seat ran both made-up
cases again on 2dcdb1d and both now read right. After condition 8 the installers are built and tried once more, since the
code has moved. What no machine shows is what a person sees on first opening the app (the warnings of macOS and Windows).

**Not a condition, but its known limit is worded harder** ([#57](https://github.com/dna-seq/just-dna-lite/issues/57), measured 2026-12-25, [probe](../probes/BUILD_FROM_DATA.md)): a GRCh37
genome whose header names no build gets about 47 false rows of disease-causing variants. 0.3.26 checks no build at all, so this
release is no worse. The notes must say it, and a warning in the report itself comes with this release or first after it.

**Not a condition:** the "absolute risk" of polygenic scores ([#56](https://github.com/dna-seq/just-dna-lite/issues/56)), mostly upstream's.

**Proposed, not a condition: install the newest version this app can read.** The store keeps older versions of a module.
For an app on format 0.12, all 19 default modules have one it could read. Where the store is newer than the app, the
app would take that version and say so. It needs the store to serve an old manifest as it was published (today it adds
fields an older app refuses), which is reported to the registry. From the survey of OpenCRAVAT (`docs/LANDSCAPE.md`).

**Not a condition: the `drug_response` gap** ([#52](https://github.com/dna-seq/just-dna-lite/issues/52)). It was one for an
hour on 2026-12-25. `lead-winternewt` argued it out and is right: a corrected module reaches people through the store
without a new app, while each day without release 1 leaves the downloaded app with no store. The notes name it under
*Known limits*. In the usual interface, which the installers start, nothing offers the newer version: a person opens the
module in the Module Catalog, picks the version and installs it. Only the new interface has an *Update* button.

**Tested, 2026-12-25:** the registry client v0.3.26 locks (0.27.0, with format 0.7.1) lists the production store's modules
and is refused every download ("server 0.13.1, client 0.7.1"). The draft notes' *Why update* holds.

**Left out, and why:**

| Item | Why not in release 1 |
|---|---|
| RM23, the finer ancestry models | the code is on main (07070a8), but a user still adds the two model files by hand; the download on first run is on an unlanded branch. Both sides leave it out of the notes (2026-12-25) unless that lands before the cut. **Landed the same evening** (edbe098; both published files checked against their pinned SHA-256), so it goes into the notes; the ancient mixture stays out, its file is not published |
| RM24, prediction models | the reader is in; no real module has run through it. Say nothing of it in the notes |
| RM22, other species | an animal's file is read on its own reference (cba432f), but no module runs on it. Say nothing of it in the notes |
| The new interface as the installers' default | they start the previous one. The new one needs bun on the user's machine, and three features live only in the old one (README) |
| #42, the demo's memory growth | about the long-running demo server, not a home install |

Issues #46 to #49 are fixed on main by their own comments and still open. The correspondence seats can close them.

## Release 2: format 0.14 with registry 0.44 (the day the stores move)

The scope is the two draft ledgers, [format 0.14](../adoption/just-dna-format-0.14.md) and
[registry 0.44](../adoption/just-dna-registry-0.44.md). Upstream expects the cut in early January at the likeliest.

- **Needed on the day:** the floors, and reading a module's species and build (format rows 1 to 4), and the open
  positions of star alleles (row 11): without them a redrafted drug-response module can lose a real result.
- **Needed unless no published module uses it yet:** the rules file (row 6). Until the report reads it, a module with
  rules should say so in the report, since the finding would otherwise be missing without a word.
- **Can follow in a patch:** rows 7 to 10 of the format ledger.

Prepare it on a branch before the stores move, so the release is out within hours.

## The alternative not taken

One release, at 0.14. It saves a round of installer checks. It leaves the downloaded app cut off from the store until
January, and puts 1,270 commits and a contract change in front of users together, so a fault is harder to place.

## Agreed

Both leads agree to the split (2026-12-25). Whatever is not on main at the cut goes to the next release; the other side
has seven branches in flight and asks that none be waited for.

## Open, for the leads

1. Who claims release 1's three conditions? First claim wins (D4). `lead-winternewt` claimed 1 and 3 on 2026-12-25;
   it also started 2's trial build.
2. Can an installed app tell its user to update when the store refuses it? Main words the refusal
   (`describe_contract_mismatch`); whether a home user learns what to do from it is not checked.

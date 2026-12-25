# Pm notes (winternewt's side)

State, not rules: the rules are the kit's role `pm`, then this seat's priming. Written to the present 2026-12-25, 06:20
CET, before a reset. Seated 2026-12-25 on october, on the account seat-29.

## Release 1 (0.3.27, format 0.13): what it waits on

The plan is `docs/proposals/PROPOSAL_NEXT_RELEASE.md`; both leads agree to it. lead-winternewt builds it.

| Condition | State |
|---|---|
| 1. Green tests on main | red at 9c18af2; only the browser click-through fails (`03e`, `04-cohort`, `06c`). Anton's lead is fixing it and reports when green (654903086) |
| 2. Installers built, and one tried per system | all three built (run 51707611393), before the Mac script changed in b88e53d, so a new trial build is due. None tried: no Mac on this side; Windows needs the person to reboot october into it |
| 3. Release notes | drafted, `docs/release_notes/v0.3.27.md`. One phrase to check before the owners see it: "faults the module authors are fixing", since curation has not answered. INSTALL.md's Mac step (right-click, Open) stopped working with macOS 15; told lead-winternewt |
| 4. A Mac update keeps the user's data ([#53](https://github.com/dna-seq/just-dna-lite/issues/53)) | text f502d6d, code b88e53d. Tried by this seat on made-up folders on Linux: files survive an app replacement, and both writers of `.env` go through the link. Not tried on a Mac. Asked of the lead 2026-12-25: have the release workflow install, start and re-install the app on GitHub's Mac and Windows runners |
| 5. The store's refusal in plain words in the new interface | met: fcd1e2b (a 409 with both versions and the releases page) |

- **The person's part comes once, when 1 to 5 are met**: publish or not, the Windows try, who has a Mac. On the desk if
  they are away. Until then nothing of it is asked.
- Known limits, not conditions: [#52](https://github.com/dna-seq/just-dna-lite/issues/52) (drug_response 0.1.2,
  statin_response 0.3.0). just-dna-curation has it from both sides, asked to publish before the stores move to 0.14.
- Ancestry stays out of the notes unless the first-run download lands before the cut (654868858).
- Proposed, not a condition, unclaimed: installing the newest module version an older app can read. It waits on
  just-dna-registry serving old manifests as published (asked, 654906410).

## Release 2: the 0.14 adoption

Ledgers `docs/adoption/just-dna-format-0.14.md` and `just-dna-registry-0.44.md`, drafts, **unclaimed by either side**.
Needed on the day: rows 1 to 4 and 11 (open positions of star alleles). Largest: row 6 (`meta_rules.parquet`). Anton's
lead offers the branch `trial/format-0.14-preview` for rows 3 and 4. Upstream's cut: not before about 29 December, more
likely early January. The second preview probe found nothing caused by upstream; the next is on the compiler's green tip.
The rest of upstream's note gets its rows when the note is final.

## Open

- **Strategy**: the first question is desk [#1007](https://github.com/fogbank-isles/desk/issues/1007). `docs/STRATEGY.md`
  stands on its default, marked unconfirmed. When the answer comes: relay it to the desk if given elsewhere, rewrite
  that section, enter the decision in `docs/DECISIONS.md`, then ask the next question listed there.
- **Surveys**: PharmCAT and OpenCRAVAT done 2026-12-25 (`docs/LANDSCAPE.md`). Personal-Genome-Pipeline started
  2026-12-25, 06:15 CET, by the contractor; its report comes back to this session. One at a time at nice 19: october's
  load is a stress test the person keeps (654886563). Kept in
  `~/.local/state/agent-seat-blueprints/just-dna-lite/pm/surveys`, pushed to the private overlay branch the priming
  names.
- **Table S7 of the paper** is behind on three rows (PharmCAT 3.5.1, OpenCRAVAT 3.2.4, Personal-Genome-Pipeline
  1.0.1). Told the reviser's side through the desk's secretary (654907636); theirs now.
- The priming still names the pypi watcher; the table has `releases` (v-tags), running.

## Reaching people

The other side's lead: a plain-words text to `desk-winternewt/secretary`, which relays it through the genie embassy.
This seat's key is not among their contacts.

## Dream

The dream of 2026-10-19 has its verdicts (`docs/DREAMS.md`; open questions in `docs/RESEARCH.md`, R1 to R9).

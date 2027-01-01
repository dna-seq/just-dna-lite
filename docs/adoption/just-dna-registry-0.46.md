# Adoption ledger: just-dna-registry 0.46 (preview)

Upstream note: just-dna-registry `docs/INTEGRATION_0_46.md` on its branch `0.46`, read at afb5e96 by correspondence-winternewt on 2026-12-29, the day it was
opened. Fuller drafts were read at e70e5d7 and 80ee479 (branch `format-0.16-adoption`) that night. **Not released**: its own half has an ETA of 10 January 2027, and the half that needs format 0.16 moves to 0.47 if 0.16 is not out by then (0.16.0 was cut on 1 January). With format 0.16, server and clients move together again. Read again 2026-12-30 at 5b62031c: rows 7 and 8 are new; the release follows format 0.16, by 10 January. Read on 2027-01-01 to 94cb78c (branch `format-0.16-adoption`, written for the cut 0.16.0, 701589e0): rows 9 to 11 are new. The release follows as soon as PyPI serves format 0.16.0. Read it again at the release. Ledger kept by
`pm-winternewt` under D10. A row is closed when it names its commit and test, or why not.

**Needed before the public store moves: row 1.** An installed app cannot be repaired afterwards without an update. **The store does not wait for it** (the registry's pm, 2026-12-30, its commit 3e3e87c, from its D16 and
D17): production follows format 0.16's cut, possible any day from 1 January. On an older app only a new account whose name starts with "test" is refused.

| # | Upstream item | State | What it means here |
|---|---|---|---|
| 1 | Production refuses a new account handle, organisation or organisation namespace starting with `test-` (422 `test_data_on_prod`) unless `allow_test_data` is sent | **met** on main: 0efbecd2, `tests/test_registry_handle.py`; released in 0.3.30, 2027-01-01 | our `derive_handle` made such a handle from the name "Test" or "Test-Lab". It no longer does: [#74](https://github.com/dna-seq/just-dna-lite/issues/74) |
| 2 | The same rule for a personal namespace | met | we ask `requires_allow_test_data` first |
| 3 | The same rule for `registry_org_cli` | open, small | it prints the refusal and has no flag to pass; only a maintainer runs it |
| 4 | Accounts that already exist | not affected | the rule is for new ones. The store's cleanup of test data goes by the same prefix, today already |
| 5 | Five more authored tables for any own list of files (with format 0.16) | met | a publish sends the module's folder whole |
| 6 | A card's `facts` say whether a module carries `heritability`, `condition_facts` or an `ancestry_panel`, and the module list filters on each (with format 0.16) | optional, small | our Catalog reads no `facts`, so a module that is only a panel would show as one with no variants. Build with row 3 of the format 0.16 ledger |
| 7 | `/check` names the citations whose whole text lacks an authored quote (`enrichment.literature.quotes_not_found`), and why an animal's rsID got no position | not applicable today | our *Check* asks whether the store would accept a module and reads neither field. Worth showing if module authors use that button |
| 8 | Counts per clinical significance are zeros, no longer empty, for a module with no variants | not affected | no code of ours reads `clin_sig_counts` (searched 2026-12-30) |
| 9 | Have `just-prs>=0.12.9` before reading a module compiled by 0.16 (a constant row in an identity score) | met | our floor is 0.12.15 |
| 10 | The server builds every Catalog module again after its move, so each gets a new patch version (correspondence-winternewt, 657708389, from the registry's branch) | open, check on the day | an installed 0.3.30 keeps the newest version it can read and says a newer app is needed. Confirm it against the real store once the first rebuilt modules are up |
| 11 | Specs enriched with a 0.16 preview, stored "quote not found" answers, two rows sharing an rsID and a coordinate with another ALT, an animal's withheld rsIDs | not needed now | advice to module authors. The registry says no latest version on either server has the ALT pair or needs the animal fix (2027-01-01, their check, not rerun here) |

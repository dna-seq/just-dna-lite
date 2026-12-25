# Adoption ledger: just-dna-registry 0.44 (draft, 0.44 is not released)

Upstream note: just-dna-registry `docs/INTEGRATION_0_44.md` on its `0.44` branch (branch head 64724262, read
2026-12-25), a draft built against upstream's uncut `0.14`. Ledger kept by `pm-winternewt` under D10. The rows are the
items that touch this repository; the rest get theirs when the note is final. Nobody has claimed this adoption.

| # | Upstream item | State | What it means here |
|---|---|---|---|
| 1 | Move to format 0.14 first, then to 0.44, server and clients together (§ 1) | open | the same step as `just-dna-format-0.14.md`, row 1. A 0.13 client is refused by a 0.44 server on every call that checks the contract, so installs from the store stop until our release is out. The two previews install together (second probe, `just-dna-format-0.14.md`) |
| 2 | Cards, details and versions carry `species`; `null` means match nothing (§ 1, § 2) | open | goes with rows 3 and 4 of the format ledger |
| 3 | `list_modules(species=9615)` filters on the server (§ 2) | open | our store page filters after the fetch and reports `filtered_out`; the server's filter could replace that |
| 4 | A non-human module is withheld from a client older than format 0.14 (§ 2) | open | met by row 1; until then such a module does not list here |

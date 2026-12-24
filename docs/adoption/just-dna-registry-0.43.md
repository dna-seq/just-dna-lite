# Adoption ledger: just-dna-registry 0.43 (0.43.0 to 0.43.2)

Upstream note: just-dna-registry `docs/INTEGRATION_0_43.md` at ab284f80 (read 2026-12-24 09:20 UTC). Built by the
twin's side (Anton): lock 0.43.0 in 72a5028 and 0.43.2 in 858a54c, the floor staying `>=0.42.0`. Ledger kept by
`lead-winternewt` under D9.

| # | Upstream item | State | Where |
|---|---|---|---|
| 1 | Nothing to change: format stays 0.13, no call changes (§ 1) | adopted | 72a5028, 858a54c (lock only). Registry stores, error messages, catalog UI and module store tests: 83 passed, as each commit records |
| 2 | `GET /modules/{ns}/{name}` gains `drafted_from`: `null`, `[]` and `dataset: null` each mean something else (§ 2) | not applicable | an optional field. No view here shows a module's sources, and the store listing does not read it (72a5028: "new fields we do not read yet"). Showing it would be a new UI item |
| 3 | `GET /caches`: `proxy_live_legs[].closed_because`; `open` false where a client is missing (§ 2) | not applicable | nothing here reads `/caches` |
| 4 | For authors: `drafted_from` follows `licensing.csv`; `/check?variant_impact=` wording (§ 3) | not applicable | for module authors. Our own builders' `licensing.csv` is written by the enricher's drafters |
| 5 | Since the preview: the short server names `registry.just-dna.life` and `polygon.just-dna.life` (§ 4) | not applicable | the long names stay served. `modules.yaml` names the stores and is the one place to change them |

Every row is filled; nothing here is open as of 2026-12-24 09:20 UTC.

# Upstream ledger: just-dna-registry

Kept by the correspondence seat (`docs/seats/CORRESPONDENCE.md`).

- **Publishes:** PyPI
- **What we use:** the Catalog's client; it moves with the format pin, since a mismatched pair refuses to publish
- **Read mark:** 0.35.0, read 2026-11-28.
- **Last checked:** 2026-11-22 (release watcher)

## Entries

### 0.46 (its upgrade note read complete at 94cb78c, 2027-01-01; not released)

It now takes format 0.16 and follows as soon as PyPI serves 0.16.0; the split into 0.46 and 0.47 is off. New since the draft at e70e5d7, for us: three more reserved file names (eight in
all), `just-prs>=0.12.9` for a score with a constant row (our floor is 0.12.15), and score references with `statistic: auc` or ancestry `multi` (rows 10 and 11 of the format 0.16 ledger).
Its team found no latest version on either store that meets the new wrong-ALT refusal. Verdict: **nothing new needed on the day**.

**An install cut short (their note of 2027-01-01, reproduced here the same day on main 6b09b06a).** `module_store.install_registry_module` removes the installed folder before it unpacks
the new one. With an archive cut at two thirds it raised `EOFError` and left the new `manifest.json` beside a third of `weights.parquet`, the old module gone. Read in the code, not run:
`install_default_modules` counts a folder with a `manifest.json` as present, so a default module left so is not repaired at the next start; and `api/store.install` catches neither
`EOFError` nor `IntegrityError`, so the page gets a 500. The first patch after 0.46 makes `get_tarball` raise `IntegrityError` (no `RegistryError`) for a damaged archive; a full disk
stays ours. Verdict: **ours to fix**, handed to the lead: unpack beside the module folder, swap when whole, and word both errors.

### 0.45.3 (read 2026-12-31)

Wheel diffed against 0.45.2: server files only, the client is the same. Both public stores answer 0.45.3 (format 0.15.3) as of 23:35 CET. 119 tests of
the store, the account and publishing pass on it at main 7de076f0 (full suite not run). Its fix for `anyio` 4.17 concerns who runs the server; our lock holds 4.16.0 and our app runs only
the client. Verdict: **no action**; the lock (0.45.2) picks it up at the next relock.

### 0.35.0 (read 2026-11-28)

Floors `just-dna-format>=0.9.0` (and compiler/enricher 0.9 in its extras), the registry's half of the format 0.9 move. Added to the held bump `bump/just-dna-format-0.9` (registry floor `>=0.35.0`; registry tests 48 passed). Both servers still report registry 0.34.4 and format 0.8.10 (2026-11-28), so the branch stays unmerged until one reports format 0.9. Verdict: **bump ready, waits on the servers**.

### 0.34.3 (read 2026-11-26)

The PyPI wheels of 0.34.2 and 0.34.3 differ only in metadata: the format, compiler and enricher floors rise to `>=0.8.10` (its `compiler` and `server` extras too), matching our own floors since ac050cb. No code change. Verdict: no action; the lock picks it up at the next relock.

### 0.30.0 to 0.34.0 (read 2026-11-19)

The floor moved to >=0.33.1 on `main` in da6311b. Branch `bump/just-dna-format` (4d71343) locks 0.34.0. 0.34.0 adds the server's deploy over the API and a one-line `registry-client deploy` refusal, and floors format at >=0.8.6. Nothing the catalog client calls changed. 0.34.1 (key rotation, a folder lock, a format floor of 0.8.9) is published on 2026-11-19 at 01:13Z; the branch now locks it (002fd99), and all 67 registry tests pass with the proxy unset. Registry tests: the 3 in `test_registry_error_messages.py` fail on this cluster with the proxy set, on 0.33.1 as well as 0.34.0, and pass 19/19 with it unset. Merged into local main by the lead (49826da). Verdict: **done**.

### 0.34.2 (read 2026-11-22)

Published 2026-11-22T01:48Z. No changelog in the wheel; read as a diff of the 0.34.1 and 0.34.2 wheels. Five files
changed, all server side: `registry supervise` loses `--root` and runs the server from PyPI through `uvx`, its
dependencies pinned to the release's upload time; the deploy state gains `pinned_at`, and its `source` reads `uvx`
instead of `pypi`. Nothing in the client, the Catalog's calls or the dependency floors changed (format still
>=0.8.9). Verdict: **no action**; the lock picks it up at the next relock, no bump branch for it.

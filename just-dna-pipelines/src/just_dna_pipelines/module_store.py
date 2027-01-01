"""Modules from the module store: one install path, and the default modules new users get (RM21).

Anton, 2026-12-20: the legacy modules in `just-dna-seq/annotators` on HuggingFace are dropped in favour of the
module store's versions, and a configuration file names the modules a new user gets installed. `modules.yaml`'s
`default_modules` lists registry ids (`namespace/name`, optionally `@version`); `install_default_modules` installs
each one not yet present from the production store into `CUSTOM_MODULES_DIR/{namespace}__{name}`, the same place the
Catalog installs to. A default the user removed is recorded (`decline_default`) and never reinstalled, and an
installed one is never replaced. Called by the launchers on start and by `pipelines install-defaults`.
"""

from __future__ import annotations

import errno
import gzip
import json
import shutil
import tarfile
import tempfile
import time
import zlib
from pathlib import Path
from typing import Optional

import httpx
from eliot import log_message, start_action
from filelock import FileLock
from just_dna_format.identity import parse_version
from just_dna_format.integrity import IntegrityError
from pydantic import BaseModel, ConfigDict, ValidationError

from just_dna_pipelines.module_config import MODULES_CONFIG, default_registry_store
from just_dna_pipelines.module_registry import CUSTOM_MODULES_DIR, register_downloaded_module
from just_dna_pipelines.runtime import environ_guard, load_env

with environ_guard():
    from just_dna_registry.client import RegistryClient, RegistryError, VersionMismatchError
    from just_dna_registry.version import VersionInfo


# The pauses, in seconds, before each new try of a default module the store did not serve (issue 66).
RETRY_PAUSES_S: tuple[float, ...] = (2.0, 5.0, 15.0)


def local_key(namespace: str, name: str) -> str:
    """Local registry key for a registry module: ``{namespace}__{name}``.

    Namespacing keeps a registry install from colliding with (and being shadowed by) a same-named module from
    another source or namespace. Locally-authored modules (no namespace) keep their bare name. The namespace is
    sanitized to ``[a-z0-9_]`` (``just-dna-seq`` → ``just_dna_seq``) so the key stays a valid module-name token.
    """
    if not namespace:
        return name
    safe_ns = "".join(ch if ch.isalnum() else "_" for ch in namespace.lower()).strip("_")
    return f"{safe_ns}__{name}"


class Installed(BaseModel):
    """What an install put on this computer: the version taken and, when the store holds a newer one this app's
    format cannot read, that version (`passed_over`), which the person is told about (#68)."""

    model_config = ConfigDict(frozen=True)

    path: Path
    version: str
    passed_over: Optional[str] = None

    def note(self, title: str) -> Optional[str]:
        """The sentence the person sees when a newer version was passed over, else None."""
        if self.passed_over is None:
            return None
        return (f"This app is older than the module store: {title} {self.version} installed, "
                f"{self.passed_over} needs a newer version of just-dna-lite.")


class UnreadableVersion(LookupError):
    """The store holds no version this app's format can read that the install may take: the version asked for by
    name is not readable here, or none is. Its text names what the store has and what this app can take."""


class InstallCutShort(RuntimeError):
    """The module could not be put on this computer whole: a damaged or cut download, a full disk, files in use. Its
    text is the sentence the person reads. What was installed before is untouched."""

    def __init__(self, text: str, *, on_this_computer: bool) -> None:
        super().__init__(text)
        self.on_this_computer = on_this_computer


def _readable(client: RegistryClient, namespace: str, name: str, version: str) -> bool:
    """Whether this app's format validates the version's manifest. Only a validation failure says no: any answer
    of the store's own (a refusal such as `409 client_format_too_old`, a 404, an outage) is raised as it is."""
    try:
        client.manifest(namespace, name, version)
    except ValidationError:
        return False
    return True


def version_order(version: str) -> tuple:
    """Newest first by SemVer; a version string the format cannot parse goes after every one it can."""
    try:
        return (1, parse_version(version))
    except ValueError:
        return (0, ())


def published_versions(client: RegistryClient, namespace: str, name: str) -> list[str]:
    """Every version of the module not withdrawn, newest first, over every page of the store's listing."""
    found: list[str] = []
    page = 1
    while True:
        listing = client.versions(namespace, name, page=page, per_page=100)
        items = listing.get("items", [])
        found += [item["version"] for item in items if not item.get("yanked")]
        if not items or page * int(listing.get("per_page", 100)) >= int(listing.get("total", 0)):
            break
        page += 1
    return sorted(found, key=version_order, reverse=True)


def newest_readable(client: RegistryClient, namespace: str, name: str) -> tuple[str, Optional[str]]:
    """The newest version, not withdrawn, whose manifest this app's format reads, and the newest version passed
    over on the way (None when the newest of all is readable). Raises `UnreadableVersion` when none is."""
    versions = published_versions(client, namespace, name)
    for version in versions:
        if _readable(client, namespace, name, version):
            return version, (versions[0] if version != versions[0] else None)
    if not versions:
        raise UnreadableVersion(f"{namespace}/{name} has no published version")
    raise UnreadableVersion(f"{namespace}/{name}: none of its {len(versions)} versions (newest {versions[0]}) can be "
                            "read by this version of just-dna-lite; install a newer one")


def install_registry_module(namespace: str, name: str, version: Optional[str], url: str, token: Optional[str] = None,
                            modules_dir: Optional[Path] = None) -> Installed:
    """Download one published module version and wire it into discovery, without recompiling.

    *version* None takes the newest. When the store is on another format minor than this app (a `0.x` minor is a
    contract step, `contract_compatible`), in either direction, the store is opened again without the version check,
    which just-dna-registry promises for reading (its INTEGRATION_0_45 section 2), and the install takes the newest
    version, not withdrawn, whose manifest this app's format reads (#68): an installed app keeps getting modules
    after the store moves, and a new app gets them before the store has. A version named (a pinned default, a pick
    of an older version) is installed only if this app reads it, else `UnreadableVersion`, never another version in
    its place. Another API version still refuses (`VersionMismatchError`), as does a store's own refusal. A flaky
    `/version` does not block, and any real transport error surfaces from the download itself.

    The installed folder changes only once the new one is whole beside it (`_put_in_place`); an install cut short
    raises `InstallCutShort` and leaves what was there.
    """
    dest = (modules_dir or CUSTOM_MODULES_DIR) / local_key(namespace, name)
    passed_over: Optional[str] = None
    with tempfile.TemporaryDirectory() as td:
        tarball = Path(td) / f"{dest.name}.tar.gz"
        with RegistryClient(url, token) as client:
            try:
                client.assert_compatible()
                other_format = False
            except VersionMismatchError as e:
                if e.server.api != e.client.api:
                    raise
                other_format = True
            except RegistryError:
                other_format = False
            if not other_format:
                version = version or _latest_version(client, namespace, name)
                _download(client, namespace, name, version, tarball, dest)
        if other_format:
            with RegistryClient(url, token, check_version=False) as client:
                if version is None:
                    version, passed_over = newest_readable(client, namespace, name)
                elif not _readable(client, namespace, name, version):
                    raise UnreadableVersion(
                        f"{namespace}/{name} {version} cannot be read by this version of just-dna-lite "
                        "(the module store is on another format); choose another version, or install a newer app")
                log_message(message_type="store_install_across_formats", module=f"{namespace}/{name}",
                            version=version, passed_over=passed_over)
                _download(client, namespace, name, version, tarball, dest)
        _put_in_place(tarball, dest, f"{namespace}/{name} {version}")
    register_downloaded_module(dest)
    _record_passed_over(dest.parent, dest.name, version, passed_over)
    return Installed(path=dest, version=version, passed_over=passed_over)


# Where a module is unpacked before it takes its place, on the modules' own disk so that the move is a rename. Discovery
# looks for modules directly in the modules folder, so nothing two levels down is ever listed.
STAGING = ".installing"
_NEW, _OLD = "new", "old"


def _cut_short(what: str, dest: Path, error: Exception) -> InstallCutShort:
    """The sentence for one failed install, by what stopped it, and whether an earlier version still works."""
    kept = "The version you had is still installed." if missing_part(dest) is None else "Nothing was installed."
    if isinstance(error, OSError) and not isinstance(error, tarfile.TarError) and error.errno is not None:
        reason = ("there is not enough free space on this computer" if error.errno in (errno.ENOSPC, errno.EDQUOT)
                  else f"its files could not be written on this computer ({error.strerror})")
        return InstallCutShort(f"{what} was not installed: {reason}. {kept}", on_this_computer=True)
    return InstallCutShort(f"{what} was not installed: the download arrived incomplete or damaged. {kept} Try again.",
                           on_this_computer=False)


def _download(client: RegistryClient, namespace: str, name: str, version: str, tarball: Path, dest: Path) -> None:
    """Fetch the archive. A store that cannot be reached raises as it is (`store_is_away` reads it)."""
    try:
        client.get_tarball(namespace, name, version, tarball)
    except (ConnectionError, TimeoutError):
        raise
    except (OSError, IntegrityError) as e:
        raise _cut_short(f"{namespace}/{name} {version}", dest, e) from e


def missing_part(module_dir: Path) -> Optional[str]:
    """Why an installed module is not whole, None when it is: its manifest is absent or unreadable, or a file the
    manifest lists is absent or shorter than stated. An install of 0.3.30 or older that was cut short left such a
    folder. Sizes only, since every page asks; whether the contents match is `hf_modules.check_module_files`."""
    try:
        manifest = json.loads((module_dir / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "it has no manifest.json"
    except ValueError:
        return "its manifest.json cannot be read"
    for entry in (manifest.get("artifact") or {}).get("files") or []:
        path = module_dir / entry["name"]
        if not path.is_file():
            return f"{entry['name']} is missing"
        if path.stat().st_size < (entry.get("size") or 0):
            return f"{entry['name']} is cut short"
    return None


def _finish_interrupted(modules_dir: Path) -> None:
    """Tidy what an install that was killed left in `STAGING`, under the install lock: a module moved out of the way
    whose successor never took its place goes back, everything else there is a copy and is removed."""
    staging = modules_dir / STAGING
    if not staging.is_dir():
        return
    for old in sorted(staging.glob(f"*/{_OLD}")):
        home = modules_dir / old.parent.name
        if not home.exists():
            old.rename(home)
            log_message(message_type="store_install_interrupted_restored", module=home.name)
    shutil.rmtree(staging, ignore_errors=True)


def install_lock(modules_dir: Path) -> FileLock:
    """One install at a time puts files in place: the launcher, the API and the command line are separate processes."""
    modules_dir.mkdir(parents=True, exist_ok=True)
    return FileLock(modules_dir / ".install.lock")


def _put_in_place(tarball: Path, dest: Path, what: str) -> None:
    """Unpack *tarball* beside the modules, check that it is whole, and only then let it take *dest*'s place."""
    with install_lock(dest.parent):
        _finish_interrupted(dest.parent)
        staging = dest.parent / STAGING / dest.name
        new, old = staging / _NEW, staging / _OLD
        try:
            new.mkdir(parents=True)
            with gzip.open(tarball) as raw, tarfile.open(fileobj=raw, mode="r:") as tf:
                tf.extractall(new, filter="data")
                while raw.read(1 << 20):  # its checksum is compared at its very end, past the last file
                    pass
            lacking = missing_part(new)
            if lacking is not None:
                raise tarfile.ReadError(lacking)
            if dest.exists():
                dest.rename(old)
            new.rename(dest)
        except (OSError, EOFError, zlib.error, tarfile.TarError) as e:
            _finish_interrupted(dest.parent)
            log_message(message_type="store_install_cut_short", module=what, error=f"{type(e).__name__}: {e}")
            raise _cut_short(what, dest, e) from e
        shutil.rmtree(dest.parent / STAGING, ignore_errors=True)


def _behind_path(modules_dir: Path) -> Path:
    return modules_dir / ".newer_needs_newer_app.json"


def _record_passed_over(modules_dir: Path, key: str, version: str, passed_over: Optional[str]) -> None:
    """Keep, per installed module, the newest version an install passed over, so the store's listing can say that
    its newest needs a newer app instead of offering an update that would install the same version again. A
    file beside the modules, never inside one: the module's files are checked against its manifest. It
    names the format that could not read the version, since an app on another one may (#71)."""
    path = _behind_path(modules_dir)
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if passed_over is None:
        if known.pop(key, None) is None:
            return
    else:
        known[key] = {"installed": version, "passed_over": passed_over, "format": VersionInfo.local().format}
    path.write_text(json.dumps(known, indent=1), encoding="utf-8")


def newer_needs_newer_app(namespace: str, name: str, store_latest: Optional[str],
                          modules_dir: Optional[Path] = None) -> Optional[str]:
    """The store's newest version when an install here passed it over as unreadable, else None: what a listing
    says in place of an update. A newer version published since is offered again (it may be readable),
    and so is any version noted by an app on another format version, or by 0.3.28, which noted none (#71)."""
    path = _behind_path(modules_dir or CUSTOM_MODULES_DIR)
    if not store_latest or not path.exists():
        return None
    entry = json.loads(path.read_text(encoding="utf-8")).get(local_key(namespace, name))
    if not entry or entry.get("format") != VersionInfo.local().format:
        return None
    return store_latest if entry.get("passed_over") == store_latest else None


def parse_default(entry: str) -> tuple[str, str, Optional[str]]:
    """``namespace/name[@version]`` as its parts; raises on anything else."""
    ident, _, version = entry.strip().partition("@")
    namespace, slash, name = ident.partition("/")
    if not slash or not namespace or not name:
        raise ValueError(f"a default module is namespace/name[@version], not {entry!r}")
    return namespace, name, version or None


def _ledger_path(modules_dir: Path) -> Path:
    return modules_dir / ".default_modules.json"


def _read_ledger(modules_dir: Path) -> dict:
    path = _ledger_path(modules_dir)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"declined": []}


def decline_default(namespace: str, name: str, modules_dir: Optional[Path] = None) -> None:
    """Record that the user removed a default module, so it is never installed again."""
    target = modules_dir or CUSTOM_MODULES_DIR
    target.mkdir(parents=True, exist_ok=True)
    ledger = _read_ledger(target)
    ident = f"{namespace}/{name}"
    if ident not in ledger["declined"]:
        ledger["declined"].append(ident)
        _ledger_path(target).write_text(json.dumps(ledger, indent=1), encoding="utf-8")


def missing_defaults(modules_dir: Optional[Path] = None) -> list[tuple[str, str, Optional[str]]]:
    """The default modules (namespace, name, pinned version) neither installed whole nor removed by the user: what a
    start could not install, the store being out of reach (issue 66), or an install cut short left in pieces."""
    target = modules_dir or CUSTOM_MODULES_DIR
    declined = set(_read_ledger(target)["declined"])
    parts = [parse_default(entry) for entry in MODULES_CONFIG.default_modules]
    return [(ns, name, pin) for ns, name, pin in parts
            if f"{ns}/{name}" not in declined and missing_part(target / local_key(ns, name)) is not None]


def _latest_version(client: RegistryClient, namespace: str, name: str) -> str:
    module = client.get_module(namespace, name)
    version = module.get("latest_version")
    if not version:
        raise LookupError(f"{namespace}/{name} has no published version")
    return version


# What a store answers while it restarts or its proxy cannot reach it; any other status is the store's own answer.
_AWAY_STATUSES: frozenset[int] = frozenset({502, 503, 504})


def store_is_away(error: Exception) -> bool:
    """Whether a failure says the store could not be reached just now, so that waiting may help: a gateway
    status, or a connection that was refused, reset, dropped or timed out. A refusal (404, 403, a format the
    store will not serve) is the store's answer and is never tried again."""
    if isinstance(error, VersionMismatchError):
        return False
    if isinstance(error, RegistryError):
        return error.status_code in _AWAY_STATUSES
    return isinstance(error, (httpx.TransportError, ConnectionError, TimeoutError))


def install_default_modules(defaults: Optional[list[str]] = None, url: Optional[str] = None,
                            token: Optional[str] = None, modules_dir: Optional[Path] = None) -> dict[str, list[str]]:
    """Install each default module not yet present and not declined; report what happened to each. One an earlier
    install left in pieces (`missing_part`) is not present: it is installed again.

    Returns ``installed``, ``present``, ``declined`` and ``failed`` (with the reason), so the caller can say why a
    fresh install has fewer modules than listed (offline, a refused version, an unpublished name), and ``behind``:
    each installed module whose newest version this app cannot read, with the version taken (#68).

    A module the store did not serve because it was away for a moment (`store_is_away`) is tried again after each
    of `RETRY_PAUSES_S`: the store restarts for every release now, at any hour, and a first start that met one
    kept 12 of 19 defaults until the app was started again (issue 66).
    """
    target = modules_dir or CUSTOM_MODULES_DIR
    if (target / STAGING).is_dir():  # nothing is written where nothing was interrupted
        with install_lock(target):
            _finish_interrupted(target)
    entries = MODULES_CONFIG.default_modules if defaults is None else defaults
    store_url = url or default_registry_store().url
    declined = set(_read_ledger(target)["declined"])
    report: dict[str, list[str]] = {"installed": [], "present": [], "declined": [], "failed": [], "behind": []}
    store_answers = True
    with start_action(action_type="install_default_modules", count=len(entries), store=store_url):
        for entry in entries:
            namespace, name, pinned = parse_default(entry)
            ident = f"{namespace}/{name}"
            if ident in declined:
                report["declined"].append(ident)
                continue
            broken = missing_part(target / local_key(namespace, name))
            if broken is None:
                report["present"].append(ident)
                continue
            if (target / local_key(namespace, name)).exists():
                log_message(message_type="default_module_repaired", module=ident, reason=broken)
            pauses = list(RETRY_PAUSES_S) if store_answers else []
            while True:
                try:
                    installed = install_registry_module(namespace, name, pinned, store_url, token, modules_dir=target)
                    report["installed"].append(f"{ident}@{installed.version}")
                    if installed.passed_over is not None:
                        report["behind"].append(f"{ident}@{installed.version} ({installed.passed_over} needs a newer app)")
                    break
                except Exception as e:  # noqa: BLE001 — one module's failure must not stop the others; each is reported
                    if store_is_away(e) and pauses:
                        pause = pauses.pop(0)
                        log_message(message_type="default_module_tried_again", module=ident, error=str(e), pause_s=pause)
                        time.sleep(pause)
                        continue
                    # A store still away after every pause is taken as away for this start: the modules after
                    # this one are tried once each, so an offline first start waits one round, not one a module.
                    store_answers = store_answers and not store_is_away(e)
                    log_message(message_type="default_module_failed", module=ident, error=str(e))
                    report["failed"].append(f"{ident}: {e}")
                    break
    return report


def decline_if_default(installed_key: str, modules_dir: Optional[Path] = None) -> bool:
    """When the user removes an installed module that is a default (``{namespace}__{name}``), record it as declined
    so the next start does not bring it back. Returns whether it was a default."""
    for entry in MODULES_CONFIG.default_modules:
        namespace, name, _ = parse_default(entry)
        if local_key(namespace, name) == installed_key:
            decline_default(namespace, name, modules_dir)
            return True
    return False


def count_line(report: dict[str, list[str]]) -> str:
    """How many default modules this start has, in one line. The installer trials read it (macos/try_installer.sh,
    windows/try-installer.ps1), so its opening words and "N of M" stay as they are."""
    here = len(report["installed"]) + len(report["present"])
    wanted = here + len(report["failed"])
    removed = f" ({len(report['declined'])} more removed by you)" if report["declined"] else ""
    return f"Default modules on this computer: {here} of {wanted}{removed}"


def _main() -> int:
    """Install the defaults and say what happened, one line per kind; exit 0 even when some failed."""
    load_env()
    report = install_default_modules()
    if report["installed"]:
        print(f"Installed default modules: {', '.join(report['installed'])}", flush=True)
    if report["failed"]:
        print("Could not install some default modules (the app starts with what is installed): "
              + "; ".join(report["failed"]), flush=True)
    if report["behind"]:
        print("This app is older than the module store; these modules were installed at the newest version it "
              "can read: " + "; ".join(report["behind"]), flush=True)
    print(count_line(report), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())

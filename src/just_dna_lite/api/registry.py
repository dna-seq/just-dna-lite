"""The module store account and publishing over HTTP (the Reflex Catalog's account and *Publish* panes).

Stores come from ``get_registry_stores()``; the one opened by default is ``default_registry_store()``. Selection is
the caller's, per request: nothing here persists a choice, as the Reflex page never did.

**Tokens are per store and one-way.** A token is kept in that store's slot of ``registry_identity.json`` (the slot
the Reflex page reads) and mirrored into that store's own ``token_env`` through ``set_env_var``, never into another
store's variable; the environment is never read back as a token. No answer carries a token, only whether one is
set, and nothing logs one.

A publish uploads a locally installed module's spec (its ``module_spec.yaml`` and tables, from the registered
modules folder) to the store, which recompiles it; it runs in this request's worker thread and can take minutes
for a large module. Failures are worded as the Reflex page words them: a contract mismatch through
``describe_contract_mismatch`` (which side is behind), an unreachable server through ``report_registry_failure``
(naming the server).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import httpx
from eliot import log_message
from fastapi import APIRouter, HTTPException, status
from just_dna_format.manifest import read_manifest
from just_dna_pipelines.module_config import (
    RegistryStore,
    LEAD_TABLE_CSVS,
    default_registry_store,
    get_registry_store,
    get_registry_stores,
    has_lead_table,
    is_immutable_mode,
    spec_version,
)
from just_dna_pipelines.module_registry import CUSTOM_MODULES_DIR
from just_dna_pipelines.runtime import environ_guard
from pydantic import BaseModel, Field
from just_dna_lite.registry_errors import describe_contract_mismatch, report_registry_failure
from just_dna_lite.registry_identity import (
    load_store_identity,
    save_store_identity,
    set_env_var,
)

from just_dna_lite.api.guards import refuse_when_immutable, safe_component

# just-dna-registry calls a bare load_dotenv() at import; only our own load_env() decides the configuration.
with environ_guard():
    from just_dna_registry import RegistryClient, RegistryError
    from just_dna_registry.client import VersionMismatchError

#: Raw spec bytes past which the spec is packed into one archive (the server bounds the wire at 25 MiB).
PACK_ABOVE_BYTES: int = 20 * 1024 * 1024
#: Checking a token is one small request; it must not hold the request for the publish timeout.
WHOAMI_TIMEOUT_S: float = 20.0

#: The full check looks each variant up and the store caps it; a larger module gets the check of its files only.
CHECK_MAX_VARIANTS: int = 500

router = APIRouter(tags=["registry"])


class StoreView(BaseModel):
    """One registry server, and the account this machine holds there (never its token)."""

    key: str
    label: str
    url: str
    mode: str = Field(description="`prod` or `test` (a test ground)")
    description: str = ""
    is_default: bool = Field(description="The store the app opens on ($REGISTRY_URL's, else the first configured)")
    token_set: bool
    token_env: str = Field("", description="The environment variable this store's token is mirrored into")
    account: str = ""
    display_name: str = ""
    namespaces: list[str] = Field(default_factory=list, description="Namespaces the account owns, as last seen")


class StoreListing(BaseModel):
    selected: str = Field(description="The default store's key")
    stores: list[StoreView]


class TokenChange(BaseModel):
    token: str = Field(min_length=1, max_length=4096, description="Write-only: the store's bearer token")


class TokenSaved(BaseModel):
    store: StoreView
    verified: bool = Field(description="The store answered who the token belongs to; False when it could not be asked")
    message: str


class LocalModule(BaseModel):
    """A module installed on this machine, as the publish pane lists it."""

    name: str = Field(description="Its folder among the registered modules")
    catalog_name: str = Field(description="The name it publishes under (manifest identity, else the folder)")
    version: str = Field(description="The manifest's version, else the spec's; empty when neither states one")
    namespace: str = Field("", description="The namespace it was installed from, for a store install")
    title: str = ""
    has_spec: bool = Field(description="module_spec.yaml is there; only such a module can be published")


class PublishRequest(BaseModel):
    module: str = Field(description="A `name` from GET /api/registry/local-modules")
    namespace: str = Field(min_length=1, max_length=100, description="A namespace the store's account owns")
    changelog: str = Field("", max_length=4000)


class CheckRequest(BaseModel):
    module: str = Field(description="A `name` from GET /api/registry/local-modules")
    namespace: str = Field(min_length=1, max_length=100, description="A namespace the store's account owns")


class CheckResult(BaseModel):
    """What the store says a publish would meet. Nothing is published."""

    would_publish: bool
    scope: Literal["full", "files"] = Field(description="`files`: too large for the look-up of each variant, "
                                                        "so only the files and the store's own rules were checked")
    message: str
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PublishResult(BaseModel):
    store: str
    namespace: str
    name: str
    version: str
    digest: str = Field("", description="The published artifact's digest, as the store compiled it")
    recompiled: bool = Field(description="The store's compile differs from the local copy; reinstall to sync it")
    message: str


def registry_client(url: str, token: str | None, timeout: float = 600.0) -> Any:
    """A registry client for one server (the one seam tests replace)."""
    return RegistryClient(url, token, timeout=timeout)


def _store(key: str) -> RegistryStore:
    store = get_registry_store(safe_component(key, "store"))
    if store is None:
        known = ", ".join(s.key for s in get_registry_stores())
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No store {key!r}; configured: {known}")
    return store


def store_view(store: RegistryStore, default_key: str) -> StoreView:
    slot = load_store_identity(store.key)
    return StoreView(
        key=store.key, label=store.label, url=store.base_url, mode=store.mode, description=store.description,
        is_default=store.key == default_key, token_set=bool(slot.get("token")), token_env=store.token_env,
        account=slot.get("account", "") or "", display_name=slot.get("display_name", "") or "",
        namespaces=list(slot.get("namespaces") or []),
    )


def scan_local_modules() -> list[LocalModule]:
    """The registered modules folder: every directory holding a lead table, with what a publish would send."""
    if not CUSTOM_MODULES_DIR.is_dir():
        return []
    found: list[LocalModule] = []
    for directory in sorted(CUSTOM_MODULES_DIR.iterdir()):
        if not (directory.is_dir() and has_lead_table(directory)):
            continue
        catalog_name, version, namespace, title = directory.name, "", "", directory.name
        manifest_path = directory / "manifest.json"
        if manifest_path.is_file():
            manifest = read_manifest(manifest_path)
            catalog_name = manifest.identity.name or catalog_name
            version = manifest.identity.version or ""
            namespace = manifest.identity.namespace or ""
            title = manifest.display.title or title
        found.append(LocalModule(
            name=directory.name, catalog_name=catalog_name, version=version or spec_version(directory),
            namespace=namespace, title=title, has_spec=(directory / "module_spec.yaml").is_file(),
        ))
    return found


def _spec_bytes(module_dir: Path) -> int:
    return sum(f.stat().st_size for pattern in ("module_spec.yaml", "*.csv", "*.log")
               for f in module_dir.glob(pattern) if f.is_file())


def _upstream_failure(action: str, store: RegistryStore, exc: Exception) -> HTTPException:
    if isinstance(exc, VersionMismatchError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT,
                             detail=describe_contract_mismatch(store.base_url, exc.server, exc.client))
    if isinstance(exc, RegistryError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                             detail=f"{store.base_url} refused to {action} (HTTP {exc.status_code}): {exc.detail}")
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                         detail=report_registry_failure(action, store.base_url, exc))


@router.get("/api/registry/stores", operation_id="listRegistryStores")
def list_registry_stores() -> StoreListing:
    """The configured module stores, which one is the default, and per store whether a token is set and the
    account it was last seen as. On a public demo no account is shown."""
    default_key = default_registry_store().key
    views = [store_view(s, default_key) for s in get_registry_stores()]
    if is_immutable_mode():
        views = [v.model_copy(update={"token_set": False, "account": "", "display_name": "", "namespaces": []})
                 for v in views]
    return StoreListing(selected=default_key, stores=views)


@router.put(
    "/api/registry/stores/{key}/token",
    operation_id="setRegistryToken",
    dependencies=[refuse_when_immutable("Signing in to a module store")],
)
def set_registry_token(key: str, body: TokenChange) -> TokenSaved:
    """Keep a token for this store: in its identity slot and its own environment variable, never another
    store's. The store is asked whose token it is; a token it refuses (401/403) is not saved, and one that
    could not be checked (server unreachable) is saved and said to be unverified."""
    store = _store(key)
    token = body.token.strip()
    slot = load_store_identity(store.key)
    verified, message = False, ""
    try:
        with registry_client(store.base_url, token, timeout=WHOAMI_TIMEOUT_S) as client:
            who = client.whoami()
    except RegistryError as exc:
        if exc.status_code in (401, 403):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"{store.base_url} does not accept this token (HTTP {exc.status_code}); "
                                       "nothing was saved") from exc
        message = f"Saved, but {store.base_url} could not say whose token it is (HTTP {exc.status_code})."
    except (httpx.HTTPError, OSError) as exc:
        message = "Saved, unverified. " + report_registry_failure("check the token", store.base_url, exc)
    else:
        verified = True
        slot["account"] = who.get("account", "") or ""
        slot["namespaces"] = list(who.get("namespaces") or [])
        slot["display_name"] = who.get("display_name", "") or slot.get("display_name", "")
        message = f"Signed in to {store.label} as {slot['account'] or 'an account'}."
    slot["token"] = token
    save_store_identity(store.key, slot)
    if store.token_env:
        set_env_var(store.token_env, token)
    log_message(message_type="api:registry_token_saved", store=store.key, verified=verified)
    return TokenSaved(store=store_view(store, default_registry_store().key), verified=verified, message=message)


@router.delete(
    "/api/registry/stores/{key}/token",
    operation_id="forgetRegistryToken",
    dependencies=[refuse_when_immutable("Signing out of a module store")],
)
def forget_registry_token(key: str) -> StoreView:
    """Forget this store's token and account on this machine. The store's environment variable is emptied only
    where it holds the same token: another one there was put by hand. The token stays valid at the store."""
    store = _store(key)
    token = load_store_identity(store.key).get("token", "")
    save_store_identity(store.key, {})
    if token and store.token_env and os.environ.get(store.token_env) == token:
        set_env_var(store.token_env, "")
    log_message(message_type="api:registry_token_forgotten", store=store.key)
    return store_view(store, default_registry_store().key)


@router.get("/api/registry/local-modules", operation_id="listPublishableModules")
def list_local_modules() -> list[LocalModule]:
    """Modules installed on this machine, with the name and version a publish would use."""
    return scan_local_modules()


def _sendable(store: RegistryStore, module: str) -> tuple[LocalModule, str]:
    """The local module to send and the store's token, or the refusal that says what is missing."""
    name = safe_component(module, "module name")
    local = next((m for m in scan_local_modules() if m.name == name), None)
    if local is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No local module {name!r}")
    if not local.has_spec:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"{name} has no spec files (module_spec.yaml) to publish")
    if not local.version:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"{name} states no version (module.version in module_spec.yaml)")
    token = load_store_identity(store.key).get("token", "")
    if not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"No token is set for {store.label}; sign in to it first")
    return local, token


def _authored_rows(module_dir: Path) -> int:
    """Rows of the table that leads the spec, what the store's cap counts."""
    for table in LEAD_TABLE_CSVS:
        path = module_dir / table
        if path.is_file():
            with path.open(encoding="utf-8") as handle:
                return max(sum(1 for _ in handle) - 1, 0)
    return 0


@router.post(
    "/api/registry/stores/{key}/check",
    operation_id="checkModuleBeforePublishing",
    dependencies=[refuse_when_immutable("Checking a module at a store")],
)
def check_module(key: str, body: CheckRequest) -> CheckResult:
    """Ask the store whether a publish would go through; the module's files are sent and nothing is published.
    A refusal to check (429, 403, 413) is an error with its reason, never a verdict on the module."""
    store = _store(key)
    namespace = safe_component(body.namespace.strip(), "namespace")
    local, token = _sendable(store, body.module)
    module_dir = CUSTOM_MODULES_DIR / local.name
    pack = _spec_bytes(module_dir) > PACK_ABOVE_BYTES
    report: Any = None
    try:
        with registry_client(store.base_url, token) as client:
            if _authored_rows(module_dir) <= CHECK_MAX_VARIANTS:
                try:
                    report = client.check(namespace, local.catalog_name, module_dir, pack=pack)
                except RegistryError as exc:
                    if not (exc.status_code == 422 and "too_many_variants" in str(exc.detail)):
                        raise
            validation = report.validation if report is not None else client.validate(
                namespace, local.catalog_name, module_dir, pack=pack)
    except VersionMismatchError as exc:
        raise _upstream_failure("check", store, exc) from exc
    except RegistryError as exc:
        if exc.status_code == 429:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=(
                f"{store.label} allows only so many checks and is not taking another yet. This says nothing about "
                "the module; try again in a minute.")) from exc
        if exc.status_code in (401, 403):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=(
                f"{store.label} refused the check (HTTP {exc.status_code}): the token may not own the namespace "
                f"{namespace}. This says nothing about the module. {exc.detail}")) from exc
        raise _upstream_failure("check", store, exc) from exc
    except (httpx.HTTPError, OSError) as exc:
        raise _upstream_failure("check", store, exc) from exc
    full = report is not None
    passed = bool(report.would_publish) if full else bool(validation.valid and validation.would_publish_module_level)
    ref = f"{namespace}/{local.catalog_name}@{local.version}"
    message = f"{store.label} would accept {ref}." if passed else f"{store.label} would refuse {ref}."
    if not full:
        message = (f"{ref} passes the check of its files." if passed else message) + (
            " The module is too large for the store to look up each variant beforehand, so the publish itself can "
            "still find a fault.")
    elif report.skipped_reason:
        message += f" Not every check ran: {report.skipped_reason}."
    errors = list(validation.errors)
    if not passed and not errors:
        errors = [f"The same content is already published as {v.namespace}/{v.name}@{v.version}"
                  for v in validation.published_elsewhere]
    return CheckResult(would_publish=passed, scope="full" if full else "files", message=message, errors=errors,
                       warnings=list(validation.warnings))


@router.post(
    "/api/registry/stores/{key}/publish",
    operation_id="publishModule",
    dependencies=[refuse_when_immutable("Publishing a module")],
)
def publish_module(key: str, body: PublishRequest) -> PublishResult:
    """Publish a local module's spec to the store under a namespace its account owns; the store recompiles it.
    400 without a token or a spec; 409 for a version or content the store already holds, or a contract
    mismatch (which side is behind); 502 when the store refuses or cannot be reached, naming it."""
    store = _store(key)
    namespace = safe_component(body.namespace.strip(), "namespace")
    local, token = _sendable(store, body.module)
    name = local.name
    module_dir = CUSTOM_MODULES_DIR / name
    local_digest = ""
    manifest_path = module_dir / "manifest.json"
    if manifest_path.is_file():
        manifest_local = read_manifest(manifest_path)
        local_digest = manifest_local.artifact.digest if manifest_local.artifact else ""
    log_message(message_type="api:publish_started", store=store.key, namespace=namespace, module=name,
                version=local.version)
    try:
        with registry_client(store.base_url, token) as client:
            manifest = client.publish(namespace, local.catalog_name, local.version, module_dir,
                                      changelog=body.changelog, pack=_spec_bytes(module_dir) > PACK_ABOVE_BYTES)
    except VersionMismatchError as exc:
        raise _upstream_failure("publish", store, exc) from exc
    except RegistryError as exc:
        if exc.status_code == 409 and "duplicate_content" in str(exc.detail):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Not published: {exc.detail}") from exc
        if exc.status_code == 409:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Version {local.version} already exists in {namespace}; bump the version to publish changes",
            ) from exc
        if exc.status_code in (401, 403):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"{store.base_url} refused the publish (HTTP {exc.status_code}): the token for {store.label} "
                       f"may not own the namespace {namespace}. {exc.detail}",
            ) from exc
        raise _upstream_failure("publish", store, exc) from exc
    except (httpx.HTTPError, OSError) as exc:
        raise _upstream_failure(f"publish {local.catalog_name} to {namespace}", store, exc) from exc
    digest = manifest.artifact.digest if manifest is not None and manifest.artifact else ""
    recompiled = bool(digest) and bool(local_digest) and digest != local_digest
    ref = f"{namespace}/{local.catalog_name}@{local.version}"
    message = (f"Published {ref}. The store recompiled from the spec with its reference Ensembl build, so the "
               "published artifact differs from the local copy; reinstall to sync it."
               if recompiled else f"Published {ref}.")
    log_message(message_type="api:published", store=store.key, ref=ref, recompiled=recompiled)
    return PublishResult(store=store.key, namespace=namespace, name=local.catalog_name, version=local.version,
                         digest=digest, recompiled=recompiled, message=message)

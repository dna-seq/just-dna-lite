"""A module store account made here, its namespaces, and what it has published (the Reflex Catalog's account pane).

Beside ``api.registry`` (sign in, check, publish), whose token rules hold here too: a key the store mints goes to that
store's slot and its own variable and is never in an answer. Everything here changes something at the store that others
see, so each route is refused on a public demo.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Annotated, Any, Callable, Optional

import httpx
from eliot import log_message
from fastapi import APIRouter, File, HTTPException, UploadFile, status
from just_dna_pipelines.module_config import RegistryStore, default_registry_store
from pydantic import BaseModel, Field, model_validator
from just_dna_lite.registry_identity import (
    derive_handle,
    ensure_install_id,
    load_store_identity,
    save_store_identity,
    set_env_var,
)

from just_dna_lite.api import registry
from just_dna_lite.api.guards import refuse_when_immutable
from just_dna_lite.api.registry import RegistryError, StoreView, VersionMismatchError

#: A name the client writes into the store's address as it is, so nothing that means something in an address.
_ADDRESS_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,99}$")
#: Handles tried when the name's random ending is already someone's.
HANDLE_ATTEMPTS: int = 6
VERSIONS_PER_PAGE: int = 100
MAX_LOGO_BYTES: int = 2 * 1024 * 1024
_IMAGE_STARTS: dict[bytes, str] = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}

router = APIRouter(tags=["registry"])


class NewAccount(BaseModel):
    display_name: str = Field(pattern=r"^[A-Za-z0-9_]{2,32}$", description="Letters, digits and _; the public account "
                                                                           "name is made from it")


class AccountMade(BaseModel):
    store: StoreView
    message: str


class NewNamespace(BaseModel):
    namespace: str = Field(min_length=1, max_length=100)


class PublishedModule(BaseModel):
    name: str
    title: str = ""


class PublishedVersion(BaseModel):
    version: str
    withdrawn: bool = Field(description="Out of the store's listings and never its latest; still downloadable by version")
    notes: str = ""
    published: Optional[str] = None
    downloads: int = 0


class VersionChange(BaseModel):
    """What is given changes; the module's data never does."""

    withdrawn: Optional[bool] = None
    notes: Optional[str] = Field(None, min_length=1, max_length=4000)

    @model_validator(mode="after")
    def _one_change(self) -> VersionChange:
        if (self.withdrawn is None) == (self.notes is None):
            raise ValueError("give either withdrawn or notes")
        return self


class VersionChanged(BaseModel):
    message: str


def _part(value: str, what: str) -> str:
    if not _ADDRESS_PART.match(value) or ".." in value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{value!r} is not a valid {what}")
    return value


def _signed_in(key: str) -> tuple[RegistryStore, str]:
    store = registry._store(key)
    token = load_store_identity(store.key).get("token", "")
    if not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"No token is set for {store.label}; sign in to it first")
    return store, token


def _ask(action: str, store: RegistryStore, token: Optional[str], work: Callable[[Any], Any]) -> Any:
    """*work* with a client for the store; a failure names the store and, for a refusal, its reason."""
    try:
        with registry.registry_client(store.base_url, token) as client:
            return work(client)
    except VersionMismatchError as exc:
        raise registry._upstream_failure(action, store, exc) from exc
    except RegistryError as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"{store.label} has no such module or version") from exc
        if exc.status_code == 401:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=(
                f"{store.label} no longer accepts the saved token. Sign out, then sign in again.")) from exc
        if exc.status_code == 403:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=(
                f"{store.label} does not allow your account to {action} (HTTP 403): {exc.detail}")) from exc
        raise registry._upstream_failure(action, store, exc) from exc
    except (httpx.HTTPError, OSError) as exc:
        raise registry._upstream_failure(action, store, exc) from exc


def _is_published(client: Any, namespace: str, name: str) -> bool:
    try:
        return bool(client.versions(namespace, name, per_page=1)["items"])
    except RegistryError as exc:
        if exc.status_code == 404:
            return False
        raise


@router.post(
    "/api/registry/stores/{key}/account",
    operation_id="createStoreAccount",
    status_code=status.HTTP_201_CREATED,
    dependencies=[refuse_when_immutable("Making an account at a module store")],
)
def create_store_account(key: str, body: NewAccount) -> AccountMade:
    """Make an account at the store and sign in to it. The store keeps one account per installation: where this one
    made an account before, that account comes back with a new key. 409 while already signed in."""
    store = registry._store(key)
    if load_store_identity(store.key).get("token"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"This machine is signed in to {store.label} already; sign out first")
    install_id = ensure_install_id()
    asked: list[str] = []

    def register(client: Any) -> dict:
        for attempt in range(HANDLE_ATTEMPTS):
            asked.append(derive_handle(body.display_name))
            try:
                return client.register(install_id, asked[-1])
            except RegistryError as exc:
                if exc.status_code != 409 or attempt == HANDLE_ATTEMPTS - 1:    # 409: the handle is someone's
                    raise
        raise AssertionError("unreachable")

    made = _ask("make an account", store, None, register)
    account = made.get("account", "") or ""
    save_store_identity(store.key, {"token": made["token"], "account": account, "display_name": body.display_name,
                                    "namespaces": list(made.get("namespaces") or [])})
    if store.token_env:
        set_env_var(store.token_env, made["token"])
    returned = account not in asked
    log_message(message_type="api:store_account_made", store=store.key, returned=returned)
    message = (f"This machine already had an account at {store.label}, {account}. You are signed in to it again."
               if returned else f"Account {account} made at {store.label}. You are signed in.")
    return AccountMade(store=registry.store_view(store, default_registry_store().key), message=message)


@router.post(
    "/api/registry/stores/{key}/namespaces",
    operation_id="claimStoreNamespace",
    status_code=status.HTTP_201_CREATED,
    dependencies=[refuse_when_immutable("Claiming a namespace")],
)
def claim_store_namespace(key: str, body: NewNamespace) -> AccountMade:
    """Claim a namespace for the signed-in account. 409 when it is taken, 400 when the store does not take the name."""
    namespace = _part(body.namespace.strip().lower(), "namespace")
    store, token = _signed_in(key)

    def claim(client: Any) -> None:
        free = client.namespace_available(namespace)
        if not free.get("valid", False):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=(
                f"{store.label} does not take {namespace!r} as a name: use small letters, digits and hyphens, "
                "starting with a letter or a digit"))
        if not free.get("available", False):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"The namespace {namespace} is taken")
        if free.get("requires_allow_test_data"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=(
                f"{store.label} keeps names like {namespace} for tests. Choose another, or use the testing ground."))
        client.claim_namespace(namespace)

    _ask("claim a namespace", store, token, claim)
    slot = load_store_identity(store.key)
    slot["namespaces"] = list(dict.fromkeys([*(slot.get("namespaces") or []), namespace]))
    save_store_identity(store.key, slot)
    log_message(message_type="api:store_namespace_claimed", store=store.key, namespace=namespace)
    return AccountMade(store=registry.store_view(store, default_registry_store().key),
                       message=f"The namespace {namespace} is yours at {store.label}.")


@router.get(
    "/api/registry/stores/{key}/published/{namespace}",
    operation_id="listPublishedModules",
    dependencies=[refuse_when_immutable("Managing published modules")],
)
def list_published_modules(key: str, namespace: str) -> list[PublishedModule]:
    """The modules published in a namespace, by name. The store leaves out one whose every version is withdrawn, which
    could then never be brought back: such a module is found by the names of the modules on this machine."""
    _part(namespace, "namespace")
    store, token = _signed_in(key)

    def listed(client: Any) -> list[dict]:
        items: list[dict] = []
        while True:
            page = client.list_modules(namespace=namespace, page=len(items) // VERSIONS_PER_PAGE + 1,
                                       per_page=VERSIONS_PER_PAGE)
            items += page["items"]
            if len(page["items"]) < VERSIONS_PER_PAGE:
                break
        known = {m["name"] for m in items}
        for local in registry.scan_local_modules():
            if local.catalog_name not in known and local.namespace in ("", namespace) and _is_published(
                    client, namespace, local.catalog_name):
                known.add(local.catalog_name)
                items.append({"name": local.catalog_name, "title": local.title})
        return items

    return [PublishedModule(name=m["name"], title=m.get("title") or "")
            for m in sorted(_ask("list your modules", store, token, listed), key=lambda m: m["name"])]


@router.get(
    "/api/registry/stores/{key}/published/{namespace}/{name}/versions",
    operation_id="listPublishedVersions",
    dependencies=[refuse_when_immutable("Managing published modules")],
)
def list_published_versions(key: str, namespace: str, name: str) -> list[PublishedVersion]:
    """Every version of a published module, withdrawn ones too, in the store's order. 404 for no such module."""
    _part(namespace, "namespace")
    _part(name, "module name")
    store, token = _signed_in(key)

    def listed(client: Any) -> list[dict]:
        items: list[dict] = []
        while True:
            page = client.versions(namespace, name, page=len(items) // VERSIONS_PER_PAGE + 1, per_page=VERSIONS_PER_PAGE)
            items += page["items"]
            if len(page["items"]) < VERSIONS_PER_PAGE:
                return items

    return [PublishedVersion(version=v["version"], withdrawn=bool(v.get("yanked")), notes=v.get("changelog") or "",
                             published=v.get("created_at"), downloads=v.get("downloads") or 0)
            for v in _ask("list its versions", store, token, listed)]


@router.patch(
    "/api/registry/stores/{key}/published/{namespace}/{name}/versions/{version}",
    operation_id="changePublishedVersion",
    dependencies=[refuse_when_immutable("Changing a published module")],
)
def change_published_version(key: str, namespace: str, name: str, version: str, body: VersionChange) -> VersionChanged:
    """Withdraw a version or bring it back, or replace its release notes. The published data stays as it is."""
    _part(namespace, "namespace")
    _part(name, "module name")
    _part(version, "version")
    store, token = _signed_in(key)
    ref = f"{namespace}/{name}@{version}"
    if body.notes is not None:
        notes = body.notes
        _ask("change the release notes", store, token, lambda c: c.amend_changelog(namespace, name, version, notes))
        message = f"The release notes of {ref} are changed."
    elif body.withdrawn:
        _ask("withdraw a version", store, token, lambda c: c.yank(namespace, name, version))
        message = f"{ref} is withdrawn. You can bring it back at any time."
    else:
        _ask("bring a version back", store, token, lambda c: c.unyank(namespace, name, version))
        message = f"{ref} is back in the store."
    log_message(message_type="api:store_version_changed", store=store.key, ref=ref, withdrawn=body.withdrawn)
    return VersionChanged(message=message)


@router.put(
    "/api/registry/stores/{key}/published/{namespace}/{name}/versions/{version}/logo",
    operation_id="replacePublishedLogo",
    dependencies=[refuse_when_immutable("Changing a published module")],
)
def replace_published_logo(key: str, namespace: str, name: str, version: str,
                           file: Annotated[UploadFile, File()]) -> VersionChanged:
    """Replace a published version's logo with a PNG or JPEG of at most 2 MB, told by its bytes, not its name."""
    _part(namespace, "namespace")
    _part(name, "module name")
    _part(version, "version")
    store, token = _signed_in(key)
    data = file.file.read(MAX_LOGO_BYTES + 1)
    if len(data) > MAX_LOGO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="A logo may be at most 2 MB")
    kind = next((ext for start, ext in _IMAGE_STARTS.items() if data.startswith(start)), None)
    if kind is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A logo must be a PNG or a JPEG picture")
    with tempfile.TemporaryDirectory(prefix="store-logo-") as folder:
        logo = Path(folder) / f"logo.{kind}"
        logo.write_bytes(data)
        _ask("change the logo", store, token, lambda c: c.amend_logo(namespace, name, version, logo))
    log_message(message_type="api:store_logo_changed", store=store.key, ref=f"{namespace}/{name}@{version}")
    return VersionChanged(message=f"The logo of {namespace}/{name}@{version} is changed.")

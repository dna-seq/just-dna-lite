"""The module store over HTTP: browse a registry, install a module from it, remove one (Anton, 2026-12-22).

The old UI's Catalog installs and removes store modules; the new UI reaches the same functions here.
Installs go through `module_store.install_registry_module` (the Catalog's own path, into
`CUSTOM_MODULES_DIR/{namespace}__{name}`); removal through `unregister_custom_module`, and a removed default
module is recorded with `decline_if_default` so the next start does not reinstall it (RM21).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Literal, Optional

import httpx
from eliot import log_message
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.module_icons import chosen_icon
from just_dna_pipelines.lite_mcp import catalog
from just_dna_pipelines import module_config
from just_dna_pipelines.module_config import (
    MODULES_CONFIG,
    RegistryStore,
    default_registry_store,
    get_registry_store,
    get_registry_stores,
)
from just_dna_pipelines.module_registry import CUSTOM_MODULES_DIR, unregister_custom_module
from just_dna_pipelines.module_store import (InstallCutShort, Installed, UnreadableVersion, decline_if_default,
                                             install_registry_module, local_key, missing_defaults, newer_needs_newer_app, parse_default, version_order)
from just_dna_pipelines.runtime import environ_guard
from just_dna_pipelines.species import RequirementSource, module_requirement, our_assembly, resolve_species
from just_dna_lite.registry_errors import describe_contract_mismatch

with environ_guard():
    from just_dna_registry.client import RegistryClient, RegistryError, VersionMismatchError

ClientFactory = Callable[[str, Optional[str]], RegistryClient]


# The store's own listings and orders (just-dna-registry's `list_modules`; it answers 422 to any other word).
StoreGroup = Literal["all", "featured", "curated", "popular", "new", "test"]
StoreSort = Literal["name", "downloads", "recent", "stars", "popular"]


class StoreInfo(BaseModel):
    key: str
    url: str
    label: str
    default: bool


class StoreModule(BaseModel):
    namespace: str
    name: str
    title: Optional[str]
    description: Optional[str]
    icon: Optional[str]
    color: Optional[str]
    logo_url: Optional[str]
    latest_version: Optional[str]
    first_released: Optional[str] = Field(description="When the store first published the module (its created_at)")
    last_updated: Optional[str] = Field(description="When the store last changed it (its updated_at)")
    license: Optional[str]
    owner: Optional[str]
    installed_version: Optional[str]
    is_default: bool
    local_key: str
    species: str = Field(description="The species the module is for: a vocabulary id (GET /api/species), or the stated text when it names no known species")
    assembly: str = Field(description="The reference assembly the module's positions are on. An installed module runs only on a sample analysed on it")
    species_source: RequirementSource = Field(description="Where that was stated: the store's card (manifest), modules.yaml under the module's `local_key` (config), or the default, human on GRCh38")
    variant_count: Optional[int] = Field(None, description="Distinct variants of its variant list; null when the store states none or the module has no such list (a medicine or gene-type module), never 0")
    gene_count: Optional[int] = Field(None, description="Genes any of its tables name; null when none is stated")
    downloads: Optional[int] = Field(None, description="Times the store served it, all versions together")
    newer_needs_newer_app: Optional[str] = Field(None, description="The store's newest version when an install here passed it over because this app's format cannot read it (#68): no update is offered for it, a newer app is needed")


class StorePage(BaseModel):
    store: str
    url: str
    total: int
    page: int
    per_page: int
    items: list[StoreModule]
    filtered_out: int = Field(0, description="Modules of this page left out here by the species or assembly filter; `total` is the store's count for what it was asked, which holds the species")


class StoreVersion(BaseModel):
    """One published version of a store module."""

    version: str
    released: Optional[str] = Field(description="When the store published it")
    notes: Optional[str] = Field(description="What its maker wrote about it")
    installed: bool


class StoreInstall(BaseModel):
    version: Optional[str] = None
    store: Optional[str] = None


class StoreInstalled(BaseModel):
    namespace: str
    name: str
    version: str = Field(description="The version installed: the newest this app's format reads, unless one was named")
    local_key: str
    store: str
    passed_over: Optional[str] = Field(None, description="The store's newest version, when this app's format cannot read it and an older one was installed (#68)")
    note: Optional[str] = Field(None, description="The sentence to show the person when a version was passed over")


class StoreRemoval(BaseModel):
    namespace: str
    name: str
    local_key: str
    removed: bool
    declined_default: bool


def list_stores() -> list[StoreInfo]:
    default = default_registry_store().key
    return [StoreInfo(key=s.key, url=s.base_url, label=s.label, default=s.key == default) for s in get_registry_stores()]


def resolve_store(key: Optional[str]) -> RegistryStore:
    """The store a request names, else the default; an unknown key is a 404."""
    if key is None:
        return default_registry_store()
    store = get_registry_store(key)
    if store is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No module store named {key!r}")
    return store


def _token(store: RegistryStore) -> Optional[str]:
    return os.environ.get(store.token_env) or None if store.token_env else None


class MissingDefault(BaseModel):
    """A default module this installation should have and does not (its start could not install it)."""

    namespace: str
    name: str
    title: str
    version: Optional[str] = Field(description="The version the configuration pins, else null: the latest")


def missing() -> list[MissingDefault]:
    meta = module_config.MODULES_CONFIG.module_metadata
    return [MissingDefault(namespace=ns, name=name, version=pin,
                           title=getattr(meta.get(local_key(ns, name)), "title", None) or name.replace("_", " ").capitalize())
            for ns, name, pin in missing_defaults(CUSTOM_MODULES_DIR)]


def default_ids() -> set[str]:
    return {"/".join(parse_default(entry)[:2]) for entry in MODULES_CONFIG.default_modules}


def installed_version(namespace: str, name: str, modules_dir: Optional[Path] = None) -> Optional[str]:
    """The version of a store module installed here, read from its manifest, or None."""
    manifest = (modules_dir or CUSTOM_MODULES_DIR) / local_key(namespace, name) / "manifest.json"
    if not manifest.is_file():
        return None
    identity = json.loads(manifest.read_text(encoding="utf-8")).get("identity") or {}
    return identity.get("version")


def _registry_failure(store: RegistryStore, exc: Exception) -> HTTPException:
    """A 404 for what the store does not have; a 502 naming the store for anything else, a store that cannot be
    reached included (offline, the proxy unset, IPv6 only: the review, 2026-12-22, saw a bare 500). A store that
    refuses this app's format or API is a 409 saying which side is behind and what to do, the old Catalog's words
    (an app on format 0.7.1 is refused by every store serving 0.13: the pm, 2026-12-25)."""
    if isinstance(exc, VersionMismatchError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT,
                             detail=describe_contract_mismatch(store.base_url, exc.server, exc.client))
    if isinstance(exc, RegistryError):
        code = status.HTTP_404_NOT_FOUND if exc.status_code == 404 else status.HTTP_502_BAD_GATEWAY
        return HTTPException(status_code=code, detail=f"Module store {store.base_url} answered: {exc}")
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                         detail=f"Module store {store.base_url} could not be reached: {type(exc).__name__}: {exc}")


def browse(store_key: Optional[str], q: Optional[str], page: int, per_page: int,
           client: Optional[ClientFactory] = None, modules_dir: Optional[Path] = None,
           species: Optional[str] = None, assembly: Optional[str] = None, group: Optional[StoreGroup] = None, namespace: Optional[str] = None,
           sort: StoreSort = "name") -> StorePage:
    """A page of the store's modules. Each states its species and assembly, from the store's card (registry 0.44),
    else this installation's `modules.yaml`, else human on GRCh38 (RM22). *species* (a vocabulary id) is asked of the
    store, so its total and pages are right, unless a `modules.yaml` entry states a module's species itself, which the
    store cannot know. *species* and *assembly* (in any spelling the format gives it) are held to each card here too.
    *group* (one of the store's own listings), *namespace* and *sort* are the store's, passed as they are: the old
    Catalog's three choices."""
    store = resolve_store(store_key)
    client = client or RegistryClient
    defaults = default_ids()
    known = resolve_species(species).species if species else None
    states_own = any(getattr(m, "species", None) for m in module_config.MODULES_CONFIG.module_metadata.values())
    asked = {"species": known.taxon_id} if known is not None and not states_own else {}
    try:
        with client(store.base_url, _token(store)) as c:
            found = c.list_modules(q=q or None, group=group, namespace=namespace or None, sort=sort,
                                   page=page, per_page=per_page, **asked)
    except (RegistryError, httpx.HTTPError) as exc:
        raise _registry_failure(store, exc) from exc
    items = []
    filtered_out = 0
    for card in found.get("items", []):
        ns, name = card["namespace"], card["name"]
        logo = card.get("logo_url")
        # modules.yaml states a species under the name the module is discovered by, which for a store module
        # is its install key (`local_key`), never its bare name: that is another module's key (a local one's).
        # Read from the configuration in force now, as discovery does: a refresh (every install runs one)
        # reloads `module_config.MODULES_CONFIG`, and the name imported above would still be the old one.
        requirement = module_requirement(card, module_config.MODULES_CONFIG.module_metadata.get(local_key(ns, name)))
        if (species is not None and requirement.species != species) or (
                assembly is not None and our_assembly(requirement.assembly) != our_assembly(assembly)):
            filtered_out += 1
            continue
        icon, colour = chosen_icon(local_key(ns, name), card.get("icon"), card.get("color"))
        items.append(StoreModule(
            namespace=ns, name=name, title=card.get("title"),
            description=card.get("short_description") or card.get("description"),
            icon=icon, color=colour,
            logo_url=f"{store.base_url}{logo}" if logo and logo.startswith("/") else logo,
            latest_version=card.get("latest_version"),
            first_released=card.get("created_at"), last_updated=card.get("updated_at"),
            license=card.get("license"), owner=card.get("owner"),
            installed_version=installed_version(ns, name, modules_dir),
            variant_count=(card.get("stats") or {}).get("variant_count") or None,
            gene_count=(card.get("stats") or {}).get("gene_count") or None,
            downloads=card.get("downloads"),
            newer_needs_newer_app=newer_needs_newer_app(ns, name, card.get("latest_version"), modules_dir),
            is_default=f"{ns}/{name}" in defaults, local_key=local_key(ns, name),
            species=requirement.species, assembly=requirement.assembly, species_source=requirement.source,
        ))
    return StorePage(store=store.key, url=store.base_url, total=int(found.get("total", len(items))),
                     page=int(found.get("page", page)), per_page=int(found.get("per_page", per_page)), items=items,
                     filtered_out=filtered_out)


def versions(namespace: str, name: str, store_key: Optional[str], client: Optional[ClientFactory] = None,
             modules_dir: Optional[Path] = None) -> list[StoreVersion]:
    """The module's versions a person may install, newest first: withdrawn ones, and those the store marks as needing
    a rebuild for its present format, are left out, as the old Catalog left them out. Whether this app reads one is
    settled by its install, which refuses with the reason."""
    store = resolve_store(store_key)
    client = client or RegistryClient
    try:
        with client(store.base_url, _token(store)) as c:
            listed = {v["version"]: v for v in c.get_module(namespace, name).get("versions") or []}
    except (RegistryError, httpx.HTTPError) as exc:
        raise _registry_failure(store, exc) from exc
    here = installed_version(namespace, name, modules_dir)
    usable = [v for v, entry in listed.items() if not entry.get("yanked") and not entry.get("needs_upgrade")]
    return [StoreVersion(version=v, released=listed[v].get("created_at"), notes=listed[v].get("changelog") or None,
                         installed=v == here) for v in sorted(usable, key=version_order, reverse=True)]


def install(namespace: str, name: str, body: StoreInstall, client: Optional[ClientFactory] = None,
            installer: Optional[Callable[..., Installed]] = None) -> StoreInstalled:
    """Install the version named, else the newest this app's format reads (#68): on a store one format minor ahead
    or behind, the newest the store has may not be the one installed, and the answer says which was passed over. A
    version named that this app cannot read is a 409 saying so, never another version in its place. An install cut
    short is a sentence too: 502 for a damaged download, 507 where this computer could not store it."""
    store = resolve_store(body.store)
    client = client or RegistryClient
    installer = installer or install_registry_module
    token = _token(store)
    try:
        if body.version is None:
            with client(store.base_url, token) as c:
                latest = c.get_module(namespace, name).get("latest_version")
            if not latest:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                    detail=f"{namespace}/{name} has no published version on {store.base_url}")
        installed = installer(namespace, name, body.version, store.base_url, token)
    except UnreadableVersion as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InstallCutShort as exc:
        raise HTTPException(status_code=status.HTTP_507_INSUFFICIENT_STORAGE if exc.on_this_computer
                            else status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except (RegistryError, httpx.HTTPError) as exc:
        raise _registry_failure(store, exc) from exc
    catalog.refresh()
    log_message(message_type="api:store_install", module=f"{namespace}/{name}", version=installed.version,
                passed_over=installed.passed_over, store=store.key)
    return StoreInstalled(namespace=namespace, name=name, version=installed.version, local_key=local_key(namespace, name),
                          store=store.key, passed_over=installed.passed_over, note=installed.note(name))


def remove(namespace: str, name: str) -> StoreRemoval:
    key = local_key(namespace, name)
    removed = unregister_custom_module(key)
    declined = decline_if_default(key)
    catalog.refresh()
    log_message(message_type="api:store_remove", module=f"{namespace}/{name}", removed=removed, declined=declined)
    return StoreRemoval(namespace=namespace, name=name, local_key=key, removed=removed, declined_default=declined)

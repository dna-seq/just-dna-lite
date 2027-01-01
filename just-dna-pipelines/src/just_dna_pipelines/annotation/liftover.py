"""What a GRCh37 sample's lift to GRCh38 reads, whether it is in place, and how it is put in place.

A lift (`normalization.normalize_vcf`, through `just_vcf.liftover`) reads two things:

- **the chain** (`LIFT_CHAIN`), a file under `<cache>/liftover/`, checked against the SHA-256 pinned here
  whenever it is read, so a file of the same name from elsewhere is never taken for it;
- **the reference store**, just-vcf's refget store at `just_vcf.reference_dir()` (`<cache>/just-vcf/reference`
  unless `JUST_VCF_REFERENCE_DIR` names another), holding one collection labelled GRCh37 and one labelled
  GRCh38. The source REF is read from the first, the lifted REF from the second.

`liftover_problems` is the one readiness check: normalization refuses a lift with its answer, and
`prepare_liftover` (`uv run pipelines prepare-liftover`) fills only what it lists, so a second run is a no-op
and a half-built store is finished, not started over.

**Why Ensembl's chain, not UCSC's `hg19ToHg38`.** The store's GRCh37 is Ensembl's primary assembly, whose
mitochondrion is the rCRS (`MT`, 16,569 bases), as on GRCh38. Ensembl's chain maps it base for base; UCSC's
maps hg19's `chrM` (16,571 bases, the Yoruba sequence), so just-vcf leaves every `MT` row of a b37 file behind
(`chain_contig_mismatch`) and a lifted sample would lose its mtDNA. An hg19 file that states `chrM` at 16,571 is
left behind under both (`ref_unread`). On the nuclear genome the two were compared on GIAB HG002 v4.2.1
(GRCh37 benchmark lifted, against the GRCh38 benchmark): `docs/LIFTOVER.md`.
"""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import aiohttp
import fsspec
import just_vcf
import psutil
from eliot import log_message, start_action
from pydantic import BaseModel

from just_dna_pipelines.annotation.builds import LIFT_SOURCE_BUILD, TARGET_BUILD
from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.predictions.reference import GRCH38_FASTA_URL, ensure_reference_fasta, reference_fasta_candidates


class ChainSource(BaseModel):
    """A chain file: its name under `<cache>/liftover/`, where it is fetched from, and its SHA-256."""

    file_name: str
    url: str
    sha256: str


#: Ensembl's GRCh37 to GRCh38 chain (assembly_mapping, 2014-07-25, 285,250 bytes).
LIFT_CHAIN = ChainSource(
    file_name="GRCh37_to_GRCh38.chain.gz",
    url="https://ftp.ensembl.org/pub/assembly_mapping/homo_sapiens/GRCh37_to_GRCh38.chain.gz",
    sha256="351de3cd4a01d9fcffd38881981767b697090d2eba876740891b96d5c546b100",
)

#: Ensembl's GRCh37 primary assembly, the store's source collection (869,923,173 bytes gzipped). GRCh37 is
#: frozen; the release only pins the directory.
GRCH37_FASTA_URL = (
    "https://ftp.ensembl.org/pub/grch37/release-113/fasta/homo_sapiens/dna/"
    "Homo_sapiens.GRCh37.dna.primary_assembly.fa.gz"
)

#: What each assembly's download weighs (Content-Length, 2027-01-01), and where it is.
FASTA_URLS = {LIFT_SOURCE_BUILD: GRCH37_FASTA_URL, TARGET_BUILD: GRCH38_FASTA_URL}
FASTA_DOWNLOAD_BYTES = {LIFT_SOURCE_BUILD: 869_923_173, TARGET_BUILD: 881_964_081}
#: What the store keeps of one assembly.
STORE_BYTES_PER_BUILD = 1_100_000_000
BUILD_WORDS = {LIFT_SOURCE_BUILD: "the older human genome map (GRCh37)", TARGET_BUILD: "the human genome map (GRCh38)"}

#: The store's two collections, by the label each is asserted under.
STORE_BUILDS = (LIFT_SOURCE_BUILD, TARGET_BUILD)

COPY_CHUNK_BYTES = 16 * 1024 * 1024
# A stalled connection fails after this long without data; the whole download has no time limit.
SOCKET_READ_TIMEOUT_S = 300


class LiftoverInputs(BaseModel):
    """What a lift reads: the chain file (`chain_sha256` its pinned hash, or None to take it as it is), and
    the just-vcf reference store holding both assemblies."""

    chain: Path
    reference: Path
    chain_sha256: str | None = None


def ensure_just_vcf_cache_dir() -> Path:
    """just-vcf's spill directory: `JUST_VCF_CACHE_DIR` when set, else `<cache>/just-vcf`, set for it."""
    configured = os.environ.get("JUST_VCF_CACHE_DIR")
    if configured:
        return Path(configured)
    path = get_cache_dir() / "just-vcf"
    os.environ["JUST_VCF_CACHE_DIR"] = str(path)
    return path


def default_liftover_inputs() -> LiftoverInputs:
    """Where `prepare_liftover` puts the lift's inputs: `LIFT_CHAIN` under `<cache>/liftover/`, the store at
    just-vcf's `reference_dir()`. Call `runtime.load_env()` first: both paths come from the environment."""
    ensure_just_vcf_cache_dir()
    return LiftoverInputs(
        chain=get_cache_dir() / "liftover" / LIFT_CHAIN.file_name,
        reference=just_vcf.reference_dir(),
        chain_sha256=LIFT_CHAIN.sha256,
    )


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(COPY_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def chain_problem(inputs: LiftoverInputs) -> str | None:
    """Why the chain cannot be read for a lift, or None."""
    if not inputs.chain.is_file():
        return f"the chain {inputs.chain} is missing"
    if inputs.chain_sha256 is not None and file_sha256(inputs.chain) != inputs.chain_sha256:
        return f"the chain {inputs.chain} is not the pinned file (its SHA-256 differs)"
    return None


def missing_store_builds(reference: Path) -> list[str]:
    """The `STORE_BUILDS` the store at `reference` holds no single collection of (all of them when there is
    no store). A directory that is not there is never created by asking."""
    if not reference.is_dir():
        return list(STORE_BUILDS)
    store = just_vcf.ReferenceStore.open(reference)
    labels = [store.assembly_label(digest) for digest in store.collections()]
    return [build for build in STORE_BUILDS if labels.count(build) != 1]


def liftover_problems(inputs: LiftoverInputs) -> list[str]:
    """What keeps a lift from running on `inputs`; empty when it can run."""
    problems = [problem] if (problem := chain_problem(inputs)) else []
    missing = missing_store_builds(inputs.reference)
    if missing:
        problems.append(f"the reference store {inputs.reference} holds no single {' or '.join(missing)} collection")
    return problems


def download(url: str, destination: Path, sha256: str | None = None, on_progress: Callable[[int], None] | None = None,
             report_every: int = 256 * 1024 * 1024) -> Path:
    """Copy `url` to `destination` byte for byte, through a name unique to this process renamed into place,
    so a cut download never lands under the final name. With `sha256`, a file that does not match is refused
    and removed. `on_progress` gets the bytes written so far, each time `report_every` more are there."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(f"{destination.name}.{os.getpid()}.downloading")
    timeout = aiohttp.ClientTimeout(total=None, sock_read=SOCKET_READ_TIMEOUT_S)
    digest = hashlib.sha256()
    with start_action(action_type="liftover_download", url=url, dest=str(destination)):
        try:
            with fsspec.open(url, "rb", block_size=0, client_kwargs={"timeout": timeout, "trust_env": True}) as source, partial.open("wb") as target:
                written = reported = 0
                while chunk := source.read(COPY_CHUNK_BYTES):
                    target.write(chunk)
                    digest.update(chunk)
                    written += len(chunk)
                    if on_progress is not None and written - reported >= report_every:
                        on_progress(written)
                        reported = written
            if sha256 is not None and digest.hexdigest() != sha256:
                raise ValueError(f"{url}: SHA-256 {digest.hexdigest()}, expected {sha256}")
            partial.replace(destination)
        finally:
            partial.unlink(missing_ok=True)
        log_message(message_type="liftover_download_done", path=str(destination), bytes=destination.stat().st_size)
    return destination


def fasta_source(
    local: dict[str, Path], on_bytes: Callable[[int], None] | None = None
) -> Callable[[str], tuple[Path, bool]]:
    """`prepare_liftover`'s `fasta_for`: a FASTA given in `local` is used as it is; otherwise GRCh38 is the
    pipelines' own (`predictions.reference.ensure_reference_fasta`, fetched once and kept, since predictions
    read it too) and GRCh37 is fetched gzipped from `GRCH37_FASTA_URL` into `<cache>/liftover/` and deleted
    once the store holds it."""

    def fasta_for(build: str) -> tuple[Path, bool]:
        if build in local:
            return local[build], False
        if build == TARGET_BUILD:
            return ensure_reference_fasta(on_progress=on_bytes), False
        destination = get_cache_dir() / "liftover" / GRCH37_FASTA_URL.rsplit("/", 1)[1]
        return download(GRCH37_FASTA_URL, destination, on_progress=on_bytes), True

    return fasta_for


class PreparedLiftover(BaseModel):
    """What `prepare_liftover` did: the inputs now in place, and what it fetched or added."""

    inputs: LiftoverInputs
    chain_fetched: bool
    builds_added: list[str]


def prepare_liftover(
    inputs: LiftoverInputs,
    fasta_for: Callable[[str], tuple[Path, bool]],
    chain_source: ChainSource = LIFT_CHAIN,
    on_progress: Callable[[str], None] | None = None,
) -> PreparedLiftover:
    """Put in place what `liftover_problems(inputs)` lists, and nothing else.

    The chain is fetched from `chain_source` when it is missing; one present but not the pinned file is
    refused, never overwritten. Each assembly the store lacks is added from `fasta_for(build)`, which returns
    a FASTA (plain or gzipped) and whether it is a temporary copy to delete once the store holds it. just-vcf
    refuses a FASTA whose contig 1 is another assembly's length.
    """
    say = on_progress or (lambda text: None)
    chain_fetched = False
    if not inputs.chain.is_file():
        say(f"fetching the chain {chain_source.url}")
        download(chain_source.url, inputs.chain, sha256=chain_source.sha256)
        chain_fetched = True
    problem = chain_problem(inputs)
    if problem is not None:
        raise ValueError(f"{problem}; remove it to fetch the pinned chain again")
    added: list[str] = []
    for build in missing_store_builds(inputs.reference):
        fasta, temporary = fasta_for(build)
        say(f"adding {build} to the reference store {inputs.reference} from {fasta.name}")
        with start_action(action_type="liftover_store_add", build=build, fasta=str(fasta)):
            just_vcf.ReferenceStore.open(inputs.reference).add_fasta(fasta, assembly_label=build)
        if temporary:   # with the index the store wrote beside it, `<name without .fa.gz>.rgsi`
            fasta.unlink(missing_ok=True)
            fasta.with_name(fasta.name.removesuffix(".gz").removesuffix(".fa") + ".rgsi").unlink(missing_ok=True)
        added.append(build)
    left = liftover_problems(inputs)
    if left:
        raise ValueError("; ".join(left))
    return PreparedLiftover(inputs=inputs, chain_fetched=chain_fetched, builds_added=added)


class ConversionStep(BaseModel):
    """Where `fetch_for_app` stands: what it does now, in words for the person waiting, and the bytes fetched of all."""

    doing: str
    done_bytes: int
    total_bytes: int


def missing_downloads(inputs: LiftoverInputs) -> dict[str, int]:
    """What the app would fetch to make `inputs` ready, in bytes, by assembly. A GRCh38 FASTA already here (the
    predictions' own) is read where it is and costs no download."""
    here = {TARGET_BUILD} if any(path.is_file() for path in reference_fasta_candidates()) else set()
    return {build: 0 if build in here else FASTA_DOWNLOAD_BYTES[build] for build in missing_store_builds(inputs.reference)}


def space_needed(inputs: LiftoverInputs) -> int:
    """Free bytes the preparation needs at its fullest: what the store will keep and one download beside it."""
    downloads = missing_downloads(inputs)
    return STORE_BYTES_PER_BUILD * len(downloads) + max(downloads.values(), default=0)


def sweep_cut_downloads(folder: Path) -> None:
    """Remove what a killed download left in `folder`: a `*.<pid>.downloading` whose process is gone."""
    for partial in folder.glob("*.downloading"):
        pid = partial.name.split(".")[-2]
        if not (pid.isdigit() and psutil.pid_exists(int(pid))):
            partial.unlink(missing_ok=True)


def fetch_for_app(inputs: LiftoverInputs, on_step: Callable[[ConversionStep], None]) -> PreparedLiftover:
    """`prepare_liftover` as the app's button runs it (GitHub issue 75): each assembly is fetched gzipped and deleted
    once stored, so that only the store stays (about 2.2 GB; the command keeps the 3 GB GRCh38 FASTA for predictions
    too), and every 16 MiB is reported."""
    folder = get_cache_dir() / "liftover"
    sweep_cut_downloads(folder)
    downloads = missing_downloads(inputs)
    total, done = sum(downloads.values()), 0

    def fasta_for(build: str) -> tuple[Path, bool]:
        nonlocal done
        url, words = FASTA_URLS[build], BUILD_WORDS[build]
        if downloads[build] == 0:
            path, temporary = ensure_reference_fasta(), False
        else:
            before = done
            say = lambda written: on_step(ConversionStep(  # noqa: E731
                doing=f"Downloading {words}", done_bytes=min(before + written, total), total_bytes=total))
            say(0)
            path, temporary = download(url, folder / url.rsplit("/", 1)[1], on_progress=say, report_every=COPY_CHUNK_BYTES), True
            done += downloads[build]
        on_step(ConversionStep(doing=f"Storing {words}", done_bytes=done, total_bytes=total))
        return path, temporary

    return prepare_liftover(inputs, fasta_for, chain_source=LIFT_CHAIN)

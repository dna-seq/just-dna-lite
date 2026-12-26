"""V9, one person as a genome, an exome and a chip: do the three files give the same results where each reads? (RM17)

For each person with a truth set (Genome in a Bottle's benchmark VCF and confident-regions BED) three files are
made (`validation.downsample`): the benchmark VCF itself ("genome"), its calls inside a capture kit ("exome") and a
chip export at a real chip's positions, handed to the app as an all-sites VCF ("chip"). Each is annotated through
the app's own path in a private instance (`validation.instance`) on every installed module and a fixed list of
polygenic scores, and the three runs are compared:

* per module: the positions each file's run read, and for each pair of files the positions both read and how many
  of those state another genotype. That last number must be zero: the same person, the same position, one answer.
  What a smaller file loses is counted, never called an error.
* per score: the match rate and whether a percentile is shown in each file's report.

A benchmark VCF is not a full callset: it holds the variants of the confident regions only (autosomes; about 2.5 Gb
of them), so "genome" here is less than a sequenced genome gives, and the chip's reference genotypes exist only
inside those regions. The comparison is between files made from one truth, which is what makes a difference
attributable to the file type.
"""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import polars as pl
from eliot import start_action

from just_dna_pipelines.validation import downsample
from just_dna_pipelines.validation.instance import Instance
from just_dna_pipelines.validation.result import CheckResult

CHECK = "V9 one person as genome, exome and chip"
USER = "v9"
FORMS = ("genome", "exome", "chip")
PAIRS = (("genome", "exome"), ("genome", "chip"), ("exome", "chip"))
EVIDENCE_CALLED = "called"
#: `annotation.module_prs.REQUESTED_PRS_FILENAME`, named here so that reading a finished run does not import the engine.
REQUESTED_PRS_FILENAME = "requested_prs.json"
#: Twenty PGS Catalog scores of different sizes (tens of variants to over a million) and traits, fixed so that two
#: runs compare the same list. One the catalog mirror cannot score keeps its row with the reason.
DEFAULT_PGS = (
    "PGS000001", "PGS000002", "PGS000004", "PGS000010", "PGS000011", "PGS000012", "PGS000013", "PGS000018",
    "PGS000020", "PGS000030", "PGS000035", "PGS000036", "PGS000039", "PGS000043", "PGS000047", "PGS000057",
    "PGS000058", "PGS000062", "PGS000067", "PGS000296",
)


@dataclass
class Person:
    name: str
    truth_vcf: Path
    confident_bed: Path
    real_exome: Optional[Path] = None


def discover_people(truth_dir: Path, exome_dir: Optional[Path] = None) -> list[Person]:
    """The people of a truth folder: each `<NAME>_*.vcf.gz` with the one BED that starts with the same name.

    `exome_dir` may hold a real exome of the same person (`<NAME>.*.vcf.gz`; DeepVariant's when there are several),
    compared with the synthetic one.
    """
    people = []
    for vcf in sorted(truth_dir.glob("*.vcf.gz")):
        name = vcf.name.split("_", 1)[0].split(".", 1)[0]
        beds = sorted(truth_dir.glob(f"{name}_*.bed")) + sorted(truth_dir.glob(f"{name}_*.bed.gz"))
        if len(beds) != 1:
            continue
        real = sorted(exome_dir.glob(f"{name}.*.vcf.gz")) if exome_dir is not None else []
        preferred = [p for p in real if "deepvariant" in p.name.lower()] or real
        people.append(Person(name, vcf, beds[0], preferred[0] if preferred else None))
    return people


def form_path(forms_dir: Path, person: str, form: str) -> Path:
    return forms_dir / f"{person}.{form}.vcf.gz"


def build_forms(person: Person, forms_dir: Path, capture_bed: Path, chip_export: Path, chain: Path, fasta: Path) -> dict:
    """Make the person's three files in `forms_dir` and return what each step counted; made once, then reused."""
    counts_path = forms_dir / f"{person.name}.counts.json"
    if counts_path.exists() and all(form_path(forms_dir, person.name, f).exists() for f in FORMS):
        return json.loads(counts_path.read_text(encoding="utf-8"))
    forms_dir.mkdir(parents=True, exist_ok=True)
    with start_action(action_type="v9_build_forms", person=person.name):
        genome = form_path(forms_dir, person.name, "genome")
        if not genome.exists():
            shutil.copyfile(person.truth_vcf, genome)
        counts = {"exome": downsample.make_exome(person.truth_vcf, capture_bed, form_path(forms_dir, person.name, "exome"))}
        lift = downsample.chain_lifter(chain)
        reference = downsample.fasta_reference(fasta)
        export = forms_dir / f"{person.name}.chip.23andme.txt"
        counts["chip_export"] = downsample.make_chip(person.truth_vcf, person.confident_bed,
                                                     downsample.chip_sites_from_export(chip_export), lift, reference, export)
        counts["chip_vcf"] = downsample.chip_to_vcf(export, lift, reference, form_path(forms_dir, person.name, "chip"),
                                                    sample=person.name, contig_lengths=fasta_lengths(fasta))
        if person.real_exome is not None:
            # a: the synthetic exome; b: the real one, both inside the capture regions.
            counts["synthetic_against_real_exome"] = {
                "real_exome": person.real_exome.name,
                **downsample.compare_callsets(form_path(forms_dir, person.name, "exome"), person.real_exome, capture_bed)}
    counts_path.write_text(json.dumps(counts, indent=1), encoding="utf-8")
    return counts


def fasta_lengths(fasta: Path) -> dict[str, int]:
    """Contig lengths from the FASTA's index (`.fai`), by the app's contig names."""
    lengths = {}
    for line in Path(str(fasta) + ".fai").read_text(encoding="utf-8").splitlines():
        name, length = line.split("\t")[:2]
        chrom = downsample.canonical(name)
        if chrom is not None:
            lengths.setdefault(chrom, int(length))
    return lengths


def run_forms(person: Person, forms_dir: Path, instance: Instance, pgs_ids: list[str], rerun: bool = False) -> None:
    for form in FORMS:
        with start_action(action_type="v9_annotate", person=person.name, form=form):
            instance.annotate(form_path(forms_dir, person.name, form), USER, modules=None, pgs_ids=pgs_ids, rerun=rerun)


# --- reading a run ----------------------------------------------------------------------------------------------------


def sample_name(person: str, form: str) -> str:
    return f"{person}.{form}"


def read_positions(sample_dir: Path, module: str) -> Optional[dict[tuple[str, int], tuple[str, str]]]:
    """The positions a run read for a module: `(chrom, start)` to `(genotype, evidence)`. None: no such output."""
    path = sample_dir / "modules" / f"{module}_weights.parquet"
    if not path.exists():
        return None
    rows = pl.read_parquet(path, columns=None)
    if "module" not in rows.columns:
        return {}
    rows = rows.filter(pl.col("module").is_not_null())
    evidence = rows["genotype_evidence"].to_list() if "genotype_evidence" in rows.columns else [EVIDENCE_CALLED] * rows.height
    read = {}
    for chrom, start, genotype, how in zip(rows["chrom"].to_list(), rows["start"].to_list(), rows["genotype"].to_list(), evidence):
        read[(str(chrom), int(start))] = ("/".join(sorted(genotype or [])), how or EVIDENCE_CALLED)
    return read


def read_gene_calls(sample_dir: Path, module: str) -> Optional[dict[str, tuple[str, str]]]:
    """A phenotype module's calls: gene to `(status, phenotype)`. None: no such output."""
    path = sample_dir / "modules" / f"{module}_phenotypes.parquet"
    if not path.exists():
        return None
    rows = pl.read_parquet(path, columns=["gene", "status", "phenotype"])
    return {row["gene"]: (row["status"] or "", row["phenotype"] or "") for row in rows.iter_rows(named=True)}


def read_scores(sample_dir: Path) -> dict[str, dict]:
    """A run's polygenic scores by score id and who asked for it: those a module declares, from the newest report's
    run manifest, and those the run itself was asked for, from the rows the report scored and kept beside the
    sample (`REQUESTED_PRS_FILENAME`; the manifest lists the modules' scores only)."""
    scores: dict[str, dict] = {}
    manifests = sorted((sample_dir / "reports").glob("*.manifest.json"), key=lambda p: p.stat().st_mtime)
    if manifests:
        listed = json.loads(manifests[-1].read_text(encoding="utf-8")).get("polygenic_scores") or []
        scores.update({f"{row.get('pgs_id')}|{row.get('module') or 'requested'}": row for row in listed})
    requested = sample_dir / REQUESTED_PRS_FILENAME
    if requested.exists():
        for row in json.loads(requested.read_text(encoding="utf-8")).get("rows") or []:
            percentile = row.get("percentile")
            scores[f"{row.get('pgs_id')}|requested"] = {
                "pgs_id": row.get("pgs_id"), "match_rate": row.get("match_rate"),
                "status": "assessed" if percentile is not None else "not_assessed",
                "percentile": None if percentile is None else str(round(percentile)),
                "reason": row.get("reason") or row.get("error") or row.get("percentile_caveat") or None,
                "variants_matched": row.get("variants_matched"), "variants_total": row.get("variants_total")}
    return scores


def run_summary(sample_dir: Path) -> dict:
    """What the app made of a file: the facet record's reading of it and the run's coverage, summed over modules."""
    summary: dict = {}
    facet = sample_dir / "user_vcf_facet.json"
    if facet.exists():
        record = json.loads(facet.read_text(encoding="utf-8"))
        summary.update({k: record.get(k) for k in ("assembly_label", "callset_type", "absence_means", "caller")})
    normalized = sample_dir / "user_vcf_normalized.parquet"
    if normalized.exists():
        frame = pl.scan_parquet(normalized)
        summary["records_kept"] = frame.select(pl.len()).collect().item()
        summary["reference_genotype_records"] = frame.filter(pl.col("GT").is_in(["0/0", "0|0"])).select(pl.len()).collect().item()
    dropped = sample_dir / "user_vcf_filtered_out_sites.parquet"
    if dropped.exists():
        summary["sites_dropped_by_quality_filter"] = pl.scan_parquet(dropped).select(pl.len()).collect().item()
    manifest = sample_dir / "modules" / "manifest.json"
    if manifest.exists():
        totals: dict[str, int] = {}
        for module in json.loads(manifest.read_text(encoding="utf-8")).get("modules", []):
            for key, value in (module.get("coverage") or {}).items():
                totals[key] = totals.get(key, 0) + int(value)
        summary["coverage"] = totals
    return summary


# --- the comparison -------------------------------------------------------------------------------------------------


def compare_person(person: str, instance: Instance, modules: list[str]) -> dict:
    """One person's three runs: per module the positions each read and what each pair of files agrees on."""
    dirs = {form: instance.sample_dir(USER, sample_name(person, form)) for form in FORMS}
    records = {form: instance.read_record(USER, sample_name(person, form)) for form in FORMS}
    out: dict = {"person": person, "runs": {}, "modules": [], "gene_calls": [], "scores": []}
    for form in FORMS:
        record = records[form]
        out["runs"][form] = {"analysed": bool(record and record.success), "error": (record.error or "")[:500] if record else "not run",
                             **(run_summary(dirs[form]) if record and record.success else {})}
    for module in modules:
        read = {form: read_positions(dirs[form], module) if out["runs"][form]["analysed"] else None for form in FORMS}
        if all(v is None for v in read.values()):
            calls = {form: read_gene_calls(dirs[form], module) if out["runs"][form]["analysed"] else None for form in FORMS}
            if any(v is not None for v in calls.values()):
                out["gene_calls"].append({"module": module, "calls": {f: {g: list(c) for g, c in (v or {}).items()} for f, v in calls.items()}})
            continue
        entry = {"module": module, "read": {}, "inferred": {}, "pairs": []}
        for form in FORMS:
            entry["read"][form] = None if read[form] is None else len(read[form])
            entry["inferred"][form] = None if read[form] is None else sum(how != EVIDENCE_CALLED for _, how in read[form].values())
        for a, b in PAIRS:
            result = CheckResult(CHECK, module)
            if read[a] is None or read[b] is None:
                result.skip(f"module not read in the {a if read[a] is None else b} run")
            else:
                both = sorted(read[a].keys() & read[b].keys())
                for key in both:
                    result.n += 1
                    if read[a][key][0] == read[b][key][0]:
                        result.agreeing += 1
                    else:
                        result.disagreeing += 1
                        result.disagreements.append({"chrom": key[0], "start": key[1], a: list(read[a][key]), b: list(read[b][key])})
                result.extra = {"pair": f"{a} against {b}", f"only_{a}": len(read[a]) - len(both), f"only_{b}": len(read[b]) - len(both)}
            entry["pairs"].append(result.as_dict() | {"pair": f"{a} against {b}"})
        out["modules"].append(entry)
    scores = {form: read_scores(dirs[form]) if out["runs"][form]["analysed"] else {} for form in FORMS}
    for key in sorted(set().union(*[set(s) for s in scores.values()])):
        row = {"pgs_id": key.split("|")[0], "declared_by": key.split("|")[1]}
        for form in FORMS:
            score = scores[form].get(key)
            row[form] = None if score is None else {"status": score.get("status"), "match_rate": score.get("match_rate"),
                                                    "percentile": score.get("percentile"), "reason": score.get("reason")}
        out["scores"].append(row)
    return out


def percentile_shifts(people: list[dict]) -> list[dict]:
    """Per pair of files, how far the percentile of one person's score moves between them, over every person and
    score both files' reports show a percentile for: the count, the median and largest absolute move in points, and
    how many moved by more than 10."""
    out = []
    for a, b in PAIRS:
        moves = sorted(abs(float(s[a]["percentile"]) - float(s[b]["percentile"])) for p in people for s in p["scores"]
                       if s[a] and s[b] and s[a]["percentile"] is not None and s[b]["percentile"] is not None)
        middle = len(moves) // 2
        median = None if not moves else moves[middle] if len(moves) % 2 else (moves[middle - 1] + moves[middle]) / 2
        out.append({"pair": f"{a} against {b}", "n": len(moves), "median": median, "largest": moves[-1] if moves else None,
                    "over_10": sum(m > 10 for m in moves)})
    return out


# --- the written result ---------------------------------------------------------------------------------------------


def _n(value: object) -> str:
    return "n/a" if value is None else f"{value:,}" if isinstance(value, int) else str(value)


def _rate(score: Optional[dict]) -> str:
    if score is None:
        return "not in the report"
    rate = score.get("match_rate")
    shown = f"percentile {score['percentile']}" if score.get("percentile") is not None else f"no percentile ({score.get('reason') or score.get('status')})"
    return f"{rate:.3f}, {shown}" if isinstance(rate, (int, float)) else shown


def markdown(people: list[dict], builds: dict[str, dict], header: str) -> str:
    lines = [header.rstrip(), "", "## What the app made of each file", "",
             "| person | file | records kept | of them 0/0 | callset type | an absent position means | positions read | read from a call | restoration off |",
             "|---|---|---|---|---|---|---|---|---|"]
    for p in people:
        for form in FORMS:
            run = p["runs"][form]
            if not run["analysed"]:
                lines.append(f"| {p['person']} | {form} | not analysed: {run['error'][:120]} | | | | | | |")
                continue
            cov = run.get("coverage", {})
            lines.append(f"| {p['person']} | {form} | {_n(run.get('records_kept'))} | {_n(run.get('reference_genotype_records'))} | "
                         f"{run.get('callset_type')} | {run.get('absence_means')} | {_n(cov.get('read'))} of {_n(cov.get('sites'))} | "
                         f"{_n(cov.get('called'))} | {_n(cov.get('restoration_off'))} |")
    lines += ["", "*positions read*: module positions with a row in the run, summed over the modules with coordinates, of all their "
              "positions. *read from a call*: positions with a passing record of any genotype in the file.", "",
              "## Results that differ between two files of one person", "",
              "Summed over the people. *both read*: module positions with a row in both runs. *differ*: of those, the positions "
              "where the two runs state another genotype; it must be 0.", "",
              "| module | read: genome | exome | chip | genome and exome both read | differ | genome and chip both read | differ | exome and chip both read | differ |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    totals: dict[str, dict] = {}
    differing: list[str] = []
    for p in people:
        for m in p["modules"]:
            t = totals.setdefault(m["module"], {"read": dict.fromkeys(FORMS, 0), "pairs": {pair: [0, 0] for pair in (f"{a} against {b}" for a, b in PAIRS)}})
            for form in FORMS:
                t["read"][form] += m["read"][form] or 0
            for pair in m["pairs"]:
                t["pairs"][pair["pair"]][0] += pair["n"]
                t["pairs"][pair["pair"]][1] += pair["disagreeing"]
                differing += [f"- {p['person']}, {m['module']}, {pair['pair']}: {json.dumps(d)}" for d in pair["disagreements"]]
    for module, t in sorted(totals.items()):
        cells = " | ".join(f"{_n(t['pairs'][f'{a} against {b}'][0])} | {t['pairs'][f'{a} against {b}'][1]}" for a, b in PAIRS)
        lines.append(f"| {module} | {_n(t['read']['genome'])} | {_n(t['read']['exome'])} | {_n(t['read']['chip'])} | {cells} |")
    lines += ["", "### Every differing position", ""] + (differing or ["None."])
    lines += ["", "## Gene-level calls (phenotype modules)", "", "| person | module | gene | genome | exome | chip |", "|---|---|---|---|---|---|"]
    for p in people:
        for g in p["gene_calls"]:
            genes = sorted(set().union(*[set(v) for v in g["calls"].values()]))
            for gene in genes:
                cells = " | ".join(" ".join(g["calls"][form].get(gene, ["no call", ""])).strip() for form in FORMS)
                lines.append(f"| {p['person']} | {g['module']} | {gene} | {cells} |")
    lines += ["", "## Polygenic scores: match rate and whether a percentile is shown", "",
              "| person | score | declared by | genome | exome | chip |", "|---|---|---|---|---|---|"]
    shifts = percentile_shifts(people)
    for p in people:
        for s in p["scores"]:
            lines.append(f"| {p['person']} | {s['pgs_id']} | {s['declared_by']} | {_rate(s['genome'])} | {_rate(s['exome'])} | {_rate(s['chip'])} |")
    lines += ["", "### How far a percentile moves with the file", "",
              "Over every person and score with a percentile in both files. The match rate is in the table above: read "
              "the two together, since a score that states a match rate near 1 for a file holding a fraction of its "
              "positions has counted the positions the file lacks as reference genotypes.", "",
              "| files | scores with a percentile in both | median move (points) | largest move | moved by more than 10 points |",
              "|---|---|---|---|---|"]
    lines += [f"| {s['pair']} | {s['n']} | {_n(s['median'])} | {_n(s['largest'])} | {s['over_10']} |" for s in shifts]
    lines += ["", "## How the files were made", "",
              "| person | truth records | kept in the exome | chip positions | lifted and genotyped from a variant | reference genotype (inside confident regions) | outside confident regions | not lifted | unstated | records in the chip VCF | of them 0/0 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, c in sorted(builds.items()):
        e, x, v = c["exome"], c["chip_export"], c["chip_vcf"]
        lines.append(f"| {name} | {_n(e['records'])} | {_n(e['kept'])} | {_n(x['sites'])} | {_n(x['variant'])} | {_n(x['reference'])} | "
                     f"{_n(x['outside_confident'])} | {_n(x['not_lifted'])} | {_n(x['unstated'])} | {_n(v['written'])} | {_n(v['reference_genotypes'])} |")
    real = {name: c["synthetic_against_real_exome"] for name, c in builds.items() if "synthetic_against_real_exome" in c}
    if real:
        lines += ["", "## The synthetic exome against a real exome of the same person", "",
                  "Passing variant calls inside the capture regions, matched by position, REF and ALT as written.", "",
                  "| person | real exome | synthetic calls | real calls | in both | same genotype | synthetic only | real only | real calls outside the capture regions |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name, r in sorted(real.items()):
            lines.append(f"| {name} | {r['real_exome']} | {_n(r['a'])} | {_n(r['b'])} | {_n(r['both'])} | {_n(r['same_genotype'])} | "
                         f"{_n(r['a_only'])} | {_n(r['b_only'])} | {_n(r['b_outside_regions'])} |")
    return "\n".join(lines) + "\n"

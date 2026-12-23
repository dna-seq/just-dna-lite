# Runs of 23 December 2026 for Sections 4.1 and 4.2

Both were run by the lead on the cluster (Zulip 654106139), at commit `13d01a4`. The scripts are the ones that ran,
with the machine's folders written as `<checkout>`, `<data>` and `<home>`.

## cluster-timing

`job.sbatch` timed `pipelines annotate` on Anton Kulaga's published call set, three repeats, on one node
(Intel Xeon Gold 6248, 8 cores given to the job). *Full* reads the VCF into a fresh installation; *warm* reuses its
normalized file. Wall time and peak resident memory are GNU time's. `result-lines.txt` holds every run.

| Modules | Mode | Runs, s | Median, s |
|---|---|---|---|
| the ten module names of the October benchmark, in the versions of 22 December | full | 137.28, 130.72, 128.69 | 130.72 |
| the same | warm | 76.25, 178.44, 77.21 | 77.21 |
| the 19 default modules | full | 216.21, 220.27, 216.44 | 216.44 |
| the 19 default modules | warm | 127.22, 127.49, 127.38 | 127.38 |

Peak resident memory was 3,030,776 to 3,249,712 kB. The machine, the release and the module versions all differ from
the October benchmark (`../a3/`), so these times are not set beside it.

## prs-default-path

`run.py` scored Anton Kulaga's genome on every model of the LDL cholesterol concept twice: with scoring loci absent
from the VCF counted as homozygous reference (the web interface's default) and without. `run2.py` scored Livia
Zaharia's genome on the same models without counting absent loci. Percentiles are against the European panel.
`results.json` holds every model's result for Anton Kulaga's genome; `result-lines.txt` the summary lines.

Read from `results.json`: 106 models; the default path returned 98 (eight genome-wide models returned no result; the
reason was not examined). Of those 98, 90 are rated Moderate on both paths. Over the 90, the median percentile is 1.22
on the default path and 1.61 without; the two percentiles differ by more than 5 points for 17 models, most for
PGS000340 (28 variants; 99.70 against 14.07). Over each path's own Moderate models (98 and 98, not the same 98) the
medians are 1.49 and 1.64. Livia Zaharia's median is 40.32 over 94 models.

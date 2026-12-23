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

The first run (`results.json`) returned only 98 of the 106 models on the default path. The rerun (`run3.py`,
`results_rerun.json`, job 6996336) logged each score's outcome and scored all 106 on both paths, so the paper quotes the
rerun. Read from `results_rerun.json`: all 106 are rated Moderate on the default path and 98 without counting absent
loci (the other 8 Very Low). Over these 98 the median percentile is 1.28 on the default path and 1.64 without; the two
percentiles differ by more than 5 points for 21 models, most for PGS000340 (28 variants; 99.70 against 14.07). Livia
Zaharia's median is 40.32 over 94 models (`result-lines.txt`).

## cluster-control

`job.sbatch` (job 6996337, the same node) timed release 0.3.25 (commit `bb4b294`) and the current code (`f162472`), each
with the ten module versions of the October benchmark (`versions.txt`; the lead checked their digests against
`../a3/env.json`). `result-lines.txt` holds every run.

| Code | Modules | Full runs, s | Median | Warm runs, s | Median |
|---|---|---|---|---|---|
| 0.3.25 | October's ten | 75.15, 69.13, 68.18 | 69.13 | 39.80, 40.09, 40.05 | 40.05 |
| current | October's ten | 109.89, 106.73, 104.74 | 106.73 | 56.06, 50.62, 63.48 | 56.06 |

Peak resident memory: 1,991,932 to 2,125,480 kB for 0.3.25; 2,793,792 to 2,964,064 kB for the current code.

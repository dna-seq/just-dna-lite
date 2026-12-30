**just-dna-lite: where it stands** (updated 2026-12-30, 17:00 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. **Version 0.3.29 is out** since the evening of 29 December ([download](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.29)).

**Headline results**
- ✅ **The app opens a new interface**, built around people and groups of people. Genomes, reports and settings from the old one are still there, and the old one can still be opened for now.
- ✅ **The newest medicine modules can be read again** (drug response, statin response). Modules you already have are not updated by themselves: open the Module Catalog and press *Update*.
- ✅ **Three polygenic scores that 0.3.28 computed wrongly are repaired**: PGS000318, PGS000319 (death from any cause) and PGS000802 (colorectal cancer). If you computed one, compute it again.
- ✅ **Results on a man's X chromosome no longer go missing** where his file writes one letter there, as 23andMe's files do. Run the analysis again.
- ✅ **23andMe and AncestryDNA files are read** (since 0.3.27). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The installers for Windows and both kinds of Mac work on GitHub's own machines**: each started, installed all 19 modules, and kept its data when installed again ([trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52578759201), on the published version). No person has opened one yet.
- ⚠️ **Make old reports again if your file does not name its human build.** Up to 0.3.27 such a file on the older build (GRCh37) got a wrong report: about 47 false rows each in a trial, nearly all disease-causing variants the person does not have.
- ⚠️ **Ancestry can still be named wrongly for one rare kind of file** in 0.3.29: one that carries the gVCF mark on only some of its lines. Repaired on `main` for 0.3.30.
- ⚠️ **On Windows, do not uninstall before updating**: uninstalling deletes your genomes and reports without asking. Run the new installer over the old app instead. From 0.3.30 on the uninstaller asks first and keeps your data unless you say otherwise.
- ⚠️ **Some polygenic score percentiles are off.** Of 64 scores checked against another program, 45 came within one point in each of the two public genomes ([figures](https://github.com/dna-seq/just-dna-lite/blob/main/docs/manuscript/benchmarks/2026-12-30-percentiles-against-plink2/README.md)). The repair has two steps: our code is ready for 0.3.30, and a new reference file from just-prs, approved on 30 December, is not uploaded yet.

**Next**
1. ⏳ 0.3.30, proposed for 2 or 3 January, since the module store moves to its next version between about the 3rd and the 10th: the old interface is already gone from `main` ([plan](https://github.com/dna-seq/just-dna-lite/blob/main/docs/proposals/PROPOSAL_NEXT_RELEASE.md)). Left: the installer trials and an owner's yes, asked on 30 December.
2. ⏳ The public demo moves to the new interface.
3. ⏳ A person opens the installed app on Windows and on a Mac: only GitHub's machines have so far.
4. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

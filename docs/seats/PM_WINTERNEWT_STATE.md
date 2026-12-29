**just-dna-lite: where it stands** (updated 2026-12-29, 22:05 CET)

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

**Next**
1. ⏳ 0.3.30, planned for the week of 5 January: the old interface goes, once the public demo runs on the new one ([plan](https://github.com/dna-seq/just-dna-lite/blob/main/docs/proposals/PROPOSAL_NEXT_RELEASE.md)).
2. ⏳ A person opens the installed app on Windows and on a Mac: only GitHub's machines have so far.
3. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

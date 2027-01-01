**just-dna-lite: where it stands** (updated 2027-01-01, 03:15 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. **Version 0.3.30 is out** since the night of 1 January ([download and notes](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.30)).

**Headline results**
- ✅ **Removing the app on Windows no longer deletes your genomes without asking.** Install 0.3.30 over the old version and do not uninstall first: 0.3.29 and older still delete them. No person has clicked the new question yet; the silent removal was tried, also after an update from 0.3.29.
- ✅ **Only the new interface is left.** Genomes, reports and settings stay. The module creator inside the app is gone; authors use the [just-module-creator](https://github.com/dna-seq/just-module-creator) plugin.
- ✅ **The newest medicine modules can be read again** (drug response, statin response). Modules you already have are not updated by themselves: open the Module Catalog and press *Update*.
- ✅ **Three polygenic scores that 0.3.28 and older computed wrongly are repaired** (since 0.3.29): PGS000318, PGS000319 (death from any cause) and PGS000802 (colorectal cancer). If you computed one, compute it again.
- ✅ **Results on a man's X chromosome no longer go missing** where his file writes one letter there, as 23andMe's files do. Run the analysis again.
- ✅ **23andMe and AncestryDNA files are read** (since 0.3.27). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The installers for Windows and both kinds of Mac work on GitHub's own machines**: each started, installed all 19 modules, and kept its data when updated from 0.3.29 ([trial](https://github.com/dna-seq/just-dna-lite/actions/runs/53068474608)). No person has opened one yet.
- ⚠️ **Make old reports again if your file does not name its human build.** Up to 0.3.27 such a file on the older build (GRCh37) got a wrong report: about 47 false rows each in a trial, nearly all disease-causing variants the person does not have.
- ✅ **Ancestry is no longer named, often wrongly, for a rare kind of file** that lists only the places where a person differs from the reference genome.
- ⚠️ **Some polygenic score percentiles are off.** Of 64 scores checked against another program, 45 came within one point in each of the two public genomes ([figures](https://github.com/dna-seq/just-dna-lite/blob/main/docs/manuscript/benchmarks/2026-12-30-percentiles-against-plink2/README.md)). The app's half of the repair is in 0.3.30; the other half is a reference file from just-prs, approved and not uploaded yet. Scores you already computed keep their old percentiles until you compute them again.

**Next**
1. ⏳ just-prs uploads the reference file for the percentiles (just-prs's lead).
2. ⏳ The public demo moves to the new interface.
3. ⏳ The app follows the module store, which moves to its next version between about 3 and 10 January. 0.3.30 is built to go on installing modules from it.
4. ⏳ A person opens the installed app on Windows and on a Mac: only GitHub's machines have so far.
5. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

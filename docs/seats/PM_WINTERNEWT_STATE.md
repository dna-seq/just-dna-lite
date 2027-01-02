**just-dna-lite: where it stands** (updated 2027-01-02, 05:55 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. **Version 0.3.30 is out** since the night of 1 January ([download and notes](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.30)).

**Headline results**
- ✅ **Removing the app on Windows no longer deletes your genomes without asking.** Install 0.3.30 over the old version and do not uninstall first: 0.3.29 and older still delete them. No person has clicked the new question yet; the silent removal was tried, also after an update from 0.3.29.
- ✅ **Only the new interface is left.** Genomes, reports and settings stay. The module creator inside the app is gone; authors use the [just-module-creator](https://github.com/dna-seq/just-module-creator) plugin.
- ✅ **The newest medicine modules can be read again** (drug response, statin response). Modules you already have are not updated by themselves: open the Module Catalog and press *Update*.
- ✅ **Three polygenic scores that 0.3.28 and older computed wrongly are repaired** (since 0.3.29): PGS000318, PGS000319 (death from any cause) and PGS000802 (colorectal cancer). If you computed one, compute it again.
- ✅ **Results on a man's X chromosome no longer go missing** where his file writes one letter there, as 23andMe's files do. Run the analysis again.
- ⚠️ **23andMe and AncestryDNA files are read, but only after one command in a terminal** (`uv run pipelines prepare-liftover`, about 2.2 GB); genomes on the older human build need it too. The next release does this from a button in the app; it is written and its tests pass, but it is not in 0.3.30 ([#75](https://github.com/dna-seq/just-dna-lite/issues/75)). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The installers for Windows and both kinds of Mac work on GitHub's own machines**: each started, installed all 19 modules, and kept its data when updated from 0.3.29 ([trial](https://github.com/dna-seq/just-dna-lite/actions/runs/53068474608)). No person has opened one yet.
- ⚠️ **Make old reports again if your file does not name its human build.** Up to 0.3.27 such a file on the older build (GRCh37) got a wrong report: about 47 false rows each in a trial, nearly all disease-causing variants the person does not have.
- ✅ **Ancestry is no longer named, often wrongly, for a rare kind of file** that lists only the places where a person differs from the reference genome.
- ✅ **More polygenic score percentiles are right in 0.3.30.** Of 64 scores checked against another program on two public genomes, 53 and 55 now come within one point; before, 45 in each. The reference file this needs is public since 1 January, and the app fetches it by itself. Scores computed before 0.3.30 have to be computed again to get them.

**Next**
1. ⏳ The public demo moves to the new interface. Tried and ready; it waits for winternewt's yes ([desk #1637](https://github.com/fogbank-isles/desk/issues/1637)).
2. ⏳ The app follows the module store, which moves to its next version by about 10 January, perhaps within days. 0.3.30 is built to go on installing modules from it.
3. ⏳ The next release. Written, with all tests passing: a 23andMe file or an older-build genome gets its conversion data from a button in the app (about 1.8 GB to download, 16 minutes when tried), a failed module download no longer breaks the module you had, and a file with guessed (imputed) results says so. Also written: fewer correct results are left out, because the limit on how sure a reading must be went from 20 to 15 ([why](https://github.com/dna-seq/just-dna-lite/blob/main/docs/validation/quality_limit_2027-01-02.md)); after the update each genome is read again at its next analysis. Still to do: the move to the module store's next version, and trying that button in the installed app on Windows and a Mac. No date yet; it follows the store.
4. ⏳ A person opens the installed app on Windows and on a Mac: only GitHub's machines have so far.
5. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

**just-dna-lite: where it stands** (updated 2026-12-28, 21:05 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. **Version 0.3.28 is out** since the evening of 27 December ([download](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.28)).

**Headline results**
- ✅ **0.3.28 gets modules whatever format the store is on.** The store moved to format 0.15 the same evening, and 0.3.27 gets no modules any more: update. 0.3.28 takes the newest version of each module it can read.
- ✅ **The wrong "absolute risk" of a disease is gone** from the polygenic scores page. The percentile was right and is unchanged.
- ✅ **23andMe and AncestryDNA files are read** (since 0.3.27). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The app estimates how two people are related from their files** (new interface only) and compares that with the family labels you gave them. It is not a paternity test.
- ✅ **The installers for Windows and both kinds of Mac work on GitHub's own machines**: each started, installed all 19 modules, and kept its data when installed again ([trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52166513688), on the published version). No person has opened one yet.
- ✅ **Two medicine modules are corrected in the store**: drug response names the most common reduced-function CYP2C19 result, and the statin module no longer states one rare result more firmly than the file supports.
- ⚠️ **Make old reports again if your file does not name its human build.** Up to 0.3.27 such a file on the older build (GRCh37) got a wrong report: about 47 false rows each in a trial, nearly all disease-causing variants the person does not have. 0.3.28 tells the build from the file itself.
- ⚠️ **Three polygenic scores are computed wrongly in 0.3.28**: death from any cause (PGS000318 for women, PGS000319 for men) and one for colorectal cancer (PGS000802). No standard module uses them; you meet them only if you chose them yourself. Repaired on `main` for 0.3.29.

**Next**
1. ⏳ 0.3.29 is ready and tested on Windows and both kinds of Mac; it waits for an owner's yes to publish ([question](https://github.com/fogbank-isles/desk/issues/1449), planned for 30 December). It brings the newest drug response and statin response, and the three scores right ([plan](https://github.com/dna-seq/just-dna-lite/blob/main/docs/proposals/PROPOSAL_NEXT_RELEASE.md)).
2. ⏳ The same release opens the new interface instead of the old one. Your genomes and reports show there too, and the old one can still be opened for now.
3. ⏳ A person opens the installed app on Windows and on a Mac: only GitHub's machines have so far.
4. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

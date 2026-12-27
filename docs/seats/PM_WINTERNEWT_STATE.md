**just-dna-lite: where it stands** (updated 2026-12-27, 18:15 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. **Version 0.3.27 is out** since 27 December ([download](https://github.com/dna-seq/just-dna-lite/releases/tag/v0.3.27)).

**Headline results**
- ✅ **The download works with the module store again.** 0.3.26 could no longer install modules; 0.3.27 can.
- ⚠️ **0.3.27 can show an "absolute risk" for a disease that is far off**, on the usual interface's polygenic scores page. Its release notes do not say so yet. The percentile is right. Repaired on `main` for 0.3.28.
- ⚠️ **0.3.27 will stop getting modules when the store moves to format 0.15**, expected in early January. 0.3.28 is planned for that day. Modules already installed keep working.
- ✅ **23andMe and AncestryDNA files are read** (in 0.3.27). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The app estimates how two people are related from their files** (in 0.3.27, new interface only) and compares that with the family labels you gave them. It is not a paternity test.
- ✅ **The installers for Windows and both kinds of Mac work on GitHub's own machines**: each started, installed all 19 modules, and kept its data when installed again ([trial](https://github.com/dna-seq/just-dna-lite/actions/runs/52104497455), on the published version). The first start took 5 to 8 minutes in the trial before it. No person has opened one yet.
- ✅ **Two medicine modules are corrected in the store**: drug response names the most common reduced-function CYP2C19 result, and the statin module no longer states one rare result more firmly than the file supports.
- ⚠️ **In 0.3.27 a file on the older human build (GRCh37) that does not say so gets a wrong report**: in a trial, about 47 false rows each, nearly all disease-causing variants the person does not have. The report opens on a red warning. On `main` the app now tells the build from the file itself, for 0.3.28 ([#57](https://github.com/dna-seq/just-dna-lite/issues/57)).

**Next**
1. ⏳ 0.3.28 on format 0.15: its branch is cut on 2 January, and it goes out the day the stores move ([plan](https://github.com/dna-seq/just-dna-lite/blob/main/docs/proposals/PROPOSAL_NEXT_RELEASE.md)).
2. ⏳ An installed app keeps getting modules when the store changes format ([#68](https://github.com/dna-seq/just-dna-lite/issues/68)): possible and promised by the store's makers, not built yet.
3. ⏳ The other plan items: rough dates, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

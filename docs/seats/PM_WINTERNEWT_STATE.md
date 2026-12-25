**just-dna-lite: where it stands** (updated 2026-12-26, 00:03 CET)

just-dna-lite reads a person's genome file on their own computer and writes a report in plain words. The version people can download is 0.3.26, from October. The next one, 0.3.27, is being finished and is not published yet.

**Headline results**
- ⚠️ **The downloadable 0.3.26 can no longer install modules**: the module store moved to a newer format than it reads. 0.3.27 is what repairs this.
- ✅ **23andMe and AncestryDNA files are read** (on `main`). Such a file tests about 600,000 places, so the report knows nothing about any other place, and most polygenic scores get no percentile from it.
- ✅ **The app estimates how two people are related from their files** (on `main`, new interface only) and compares that with the family labels you gave them. It is not a paternity test.
- ✅ **The installers for Windows and both kinds of Mac were installed, started and updated over existing data on GitHub's own machines.** `main` has changed since, so they are built and tried again before the release. No person has opened one yet.
- ✅ **The drug response module now names the most common reduced-function CYP2C19 result** (version 0.1.3, out today). Version 0.1.2 gave most carriers of the *2 version no result. Still open: for one rare result the statin module can state a stronger effect than the file supports.
- ⚠️ **A file on the older human build (GRCh37) that does not say so gets a wrong report**: in a trial on three simulated genomes, about 47 false rows each, nearly all disease-causing variants the person does not have, and 99 % of the true results missing. The report on any file that does not name its build now opens on a red warning (on `main`). A small table can tell the builds apart ([measured](https://github.com/dna-seq/just-dna-lite/blob/main/docs/probes/BUILD_FROM_DATA.md)); the lead on the other side builds it in [after the format move](https://github.com/dna-seq/just-dna-lite/issues/57).

**Next**
1. ✅ Both module stores moved to format 0.14 at about midnight on 26 December, three hours early. Their modules are still being rebuilt, production's for over an hour.
2. ⏳ The app moves to format 0.14, which it can do now: the lead on the other side. The code is written and has been read by a second lead.
3. ⏳ A fresh install tried against the moved stores, and the installers built and tried again: lead-winternewt, after 2.
4. ⏳ Publish 0.3.27 or not: an owner, asked once 1 to 3 are done.
5. ⏳ The other plan items: rough dates from 26 December to 8 January, or what holds each one up, on the [roadmap](https://github.com/dna-seq/just-dna-lite/blob/main/docs/ROADMAP.md).

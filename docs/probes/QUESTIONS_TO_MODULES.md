# Do the installed modules answer the questions people ask about their own DNA?

A trial by `pm-winternewt`, 2026-12-26, for R6 of [RESEARCH.md](../RESEARCH.md): a question as the way in, mapped to the
modules on the machine.

**Short answer: 5 of 13 fully, 5 more in part or somewhere else in the app, 3 not at all. And more than half of the askers
already name a gene or a variant, so a plain lookup would serve them before any map of questions does.**

## How it was done

- **The questions** come from Stack Exchange (biology, bioinformatics, medical sciences, genealogy), five searches on each
  site, read by hand. Kept: those asking what a person's own DNA says. Left out: questions on file formats, tools and
  whether a test is reliable.
- **The modules** are the production store's, as downloaded on 2026-12-25: the 19 default ones, then all the others. The
  questions' genes and variants were looked up in the modules' own tables. No genome was read and no report was made.
- **What this cannot show:** the people of these sites are technical, and 13 questions are few. The shares are not a
  measure of what users in general ask.

## What came back

| Question | Names | Answered by a fresh install? |
|---|---|---|
| [Which CYP2D6 metaboliser am I?](https://biology.stackexchange.com/q/70564) | gene | **No.** No module on the store reads CYP2D6 |
| [Severe COVID-19 risk](https://biology.stackexchange.com/q/97181) | variants | **No.** None of the three variants named is in any module |
| [rs4307059 and autism](https://biology.stackexchange.com/q/107449) | variant | **No.** In no module |
| [rs35705950 in MUC5B](https://biology.stackexchange.com/q/24227) | variant | Yes, but in *Longevity genetics*, under length of life; the row's gene cell is empty |
| [Exceptional longevity](https://biology.stackexchange.com/q/2084) | no | Yes: *Longevity genetics* |
| [Anything good, such as strength or cheerfulness?](https://biology.stackexchange.com/q/8766) | no | Yes: *Muscle and strength*, *Big Five*, *Superhuman* |
| [A known disease-causing variant of a known gene](https://bioinformatics.stackexchange.com/q/17782) | any | Yes, where ClinVar lists it: *Pathogenic* |
| [Nothing said about BRCA1 and BRCA2: do I lack them?](https://medicalsciences.stackexchange.com/q/4482) | genes | Yes: *Cancer* reads both |
| [ApoB mutations that raise cholesterol](https://bioinformatics.stackexchange.com/q/20968) | variants | In part: two of the three named |
| [Haemochromatosis with normal iron](https://medicalsciences.stackexchange.com/q/744) | condition | In part: the HFE variants are read; iron over the years is a doctor's question |
| [My blood group](https://bioinformatics.stackexchange.com/q/15273) | gene | Only after adding *Blood Groups*, which is not a default module |
| [My ancestry from one VCF](https://bioinformatics.stackexchange.com/q/481) | no | Not a module: the Ancestry tab |
| [How are two files' people related?](https://genealogy.stackexchange.com/q/8086) | no | Not a module: a cohort's Family tab |

## What it means

1. **A map from questions to modules alone would miss** the Ancestry and Family tabs, and *Blood Groups*, which must be
   installed first. A map has to point at the whole app.
2. **The module's name does not lead there.** Nobody looks for a lung-scarring variant under longevity.
3. **"No module reads this" is an answer the app cannot give today.** Three askers could read the whole report and
   not learn whether the app looked. A report's search box covers one table, and the app has no search across modules.

## What this seat proposes, after 0.3.27

**A lookup by gene or rsID over the modules on this machine**, before any curated map of questions. It answers with the
modules that read it, or "no module on this machine reads CYP2D6", and with store modules that could be added, if the store
can be asked by gene (not checked). It needs no curation and says nothing about a person, so it can be wrong only about our own tables.

- **Its limit:** "read by no module" must never sound like "nothing found in you".
- **Not proposed:** a local model that picks the module. The lookup is exact and cheaper.
- **A map of questions stays open,** for the askers who name neither gene nor variant (5 of 13 here).

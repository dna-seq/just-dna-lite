# Do the installed modules answer the questions people ask about their own DNA?

A trial by `pm-winternewt`, 2026-12-26, for R6 of [RESEARCH.md](../RESEARCH.md): a question as the way in, mapped to the
modules on the machine.

**Short answer: of 16 questions, 5 are answered fully, 6 in part or somewhere else in the app, 5 not at all. Half of the
askers name a gene or a variant. A plain lookup would serve those, and nothing in the app does that today.**

## How it was done

- **The questions** come from Stack Exchange (biology, bioinformatics, medical sciences, genealogy), five searches on each
  site. The openings of 21 were read. Kept: the 16 asking what a person's own DNA says. Left out: five on file formats, tools, a
  symbol in a report, and whether a test is reliable (biology 92497 and 65201, bioinformatics 3881, medical sciences 12924,
  genealogy 14391).
- **The modules** are the production store's, as downloaded on 2026-12-25: the 19 default ones, then all the others. The
  questions' genes and variants were looked up in the modules' own tables. No genome was read and no report was made.
- **What this cannot show: how often each kind of question is asked.** The searches used words such as "23andme" and "SNP I
  have", which favour people who already name a variant, and these sites' users are technical. A survey of 1,137 customers
  of consumer tests points the other way: 68 % gave curiosity as a very important reason and 66 % ancestry, against 31 %
  for the risk of a specific disease ([Nelson 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6612532/), read through a
  summary; a sample recruited on social media).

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
| [ApoB mutations that raise cholesterol](https://bioinformatics.stackexchange.com/q/20968) | variants | In part: *Pathogenic* has two of the three. The third, rs12713559 (R3531C), is "uncertain" at Ensembl's copy of ClinVar, so it is left out rightly, and nothing says so |
| [Haemochromatosis with normal iron](https://medicalsciences.stackexchange.com/q/744) | condition | In part: the HFE variants are read; iron over the years is a doctor's question |
| [My blood group](https://bioinformatics.stackexchange.com/q/15273) | gene | Only after adding *Blood Groups*, which is not a default module |
| [My ancestry from one VCF](https://bioinformatics.stackexchange.com/q/481) | no | Not a module: the Ancestry tab |
| [How are two files' people related?](https://genealogy.stackexchange.com/q/8086) | no | Not a module: a cohort's Family tab |
| [Which part of East Asia are my ancestors from?](https://genealogy.stackexchange.com/q/3760) | no | In part: the Ancestry tab, and not from a chip file |
| [Which of two people is the parent?](https://genealogy.stackexchange.com/q/13783) | no | **No.** The app can say "parent and child", not who is who |
| [My copy-number variants](https://bioinformatics.stackexchange.com/q/22061) | no | **No.** The app reads a caller's results and calls none itself |

## What it means

1. **A map from questions to modules alone would miss** the Ancestry and Family tabs, and *Blood Groups*, which must be
   installed first. A map has to point at the whole app.
2. **The module's name does not lead there.** Nobody looks for a lung-scarring variant under longevity.
3. **"No module reads this" is an answer the app cannot give today.** Three askers could read the whole report and
   not learn whether the app looked. A report's search box covers one table. No search across modules was found in the
   web app, the new interface, the API, the MCP server or the commands.
4. **The store can already be asked by gene** (`/api/v1/modules?gene=HFE` gave five modules, `CYP2D6` none; tried
   2026-12-26). It is only as good as the gene column: asked for MUC5B it does not name *Longevity genetics*, which has the
   variant with an empty gene cell.

## What this seat proposes, after 0.3.27

**A lookup by gene or rsID over the modules on this machine.** It answers with the modules that read it, or "no module
on this machine reads CYP2D6", and with the store's modules for that gene. It needs no curation and says nothing about a
person, so it can be wrong only about our own tables.

- **Its limit:** "read by no module" must never sound like "nothing found in you".
- **It does not replace a map of questions.** It is smaller and exact, so it can come first, but it does nothing for
  askers who name neither gene nor variant: 8 of 16 here, and by the survey probably most people.
- **Not proposed:** a local model that picks the module.

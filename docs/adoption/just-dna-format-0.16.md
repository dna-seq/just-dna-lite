# Adoption ledger: just-dna-format, compiler and enricher 0.16.0 (preview)

Upstream note: just-dna-compiler `docs/INTEGRATION_0_16.md` on its branch `0.16`, read at 65959520 on 2026-12-29, the day it was opened, and on to a50909e8 that night (rows 3, 5 and 10 grew). **It still grows and
has no date**: read it again at the cut and add what is new. First read against our code by correspondence-winternewt, who also runs the probe once the
planned items are merged; the rows below were checked again on main that evening. Ledger kept by `pm-winternewt` under D10. A row is closed when it names its
commit and test, or why not.

**Needed on the day the stores move: rows 1 to 4.** The rest is optional or not ours.

| # | Upstream item | State | What our code does today, and the work |
|---|---|---|---|
| 1 | New closed values, four warning codes among them, that a 0.15 reader refuses | open | as for 0.15: raise the three floors and the registry client together, once both stores serve 0.16. The enricher too, never earlier: a store still on 0.45 may refuse a `resolution.csv` that enricher 0.16 wrote. Until then an installed app takes the newest version it can read ([#68](https://github.com/dna-seq/just-dna-lite/issues/68)) |
| 2 | `heritability.csv` becomes a table of the format, compiled to `heritability.parquet`, with status `estimated` / `not_estimated` (RM648) | open, **breaks without an error** | `report_logic.heritability_estimates` opens the CSV only, and `estimate_bar` draws a figure only for status `found`; every word it does not know reads "not known". So a stated figure would vanish from the report. Read the parquet, and both sets of words. Show numbers only for `estimated`, a zero included |
| 3 | Two new lead tables, `ancestry_markers` (RM761) and `ancestry_loadings` (RM762), for a module that says nothing about a person's variants | open, small | neither is in `module_config.LEAD_TABLES`, so discovery does not see such a module; `test_format_0_6` compares that list with the compiler's and will fail. List both, and leave the module out of a run with that reason, as for `haplotype_open_positions` |
| 4 | A score's starting value: one `constant` row in an identity model (RM757) | met in code, one text wrong | `model_caller` already adds the constant to the sum; its docstring still says an identity model has none. just-prs 0.12.9 or newer is needed for its own reader; main has 0.12.11 |
| 5 | `condition_facts.csv` / `.parquet`: how common a condition is, at what age, by sex (RM763) | optional, worth a trial | it could replace our own `section_facts.tsv` and `condition_ages.tsv`, copied from just-dna-curation by hand. A `reported_range` row may have no middle value: draw its two ends, never a midpoint. Size it once a real module carries the table |
| 6 | Ancestry reference panels as modules (RM761, and people and axes to come) | follow | just-vcf 0.3.0 takes in our ancestry methods first; what a panel module would mean for the Ancestry tab is sized after that |
| 7 | A logo is checked by its first bytes (RM764, RM768) | met | our upload route asks for PNG or JPEG by the bytes |
| 8 | A duplication matches from an overlap of 0.6 (RM752); `spec_tables` raises on an unreadable spec (RM748); `override_rows` (RM746) | not applicable | we call none of them (searched 2026-12-29). Row 1 of the 0.15 ledger, reading large deletions, would use the first |
| 9 | Enricher and literature changes (RM741 to RM743, RM767, RM670, RM770) | not applicable | for those who build modules; the app runs none of these passes |
| 10 | `score_references` rows may say `multi` in `ancestry`, for a pooled cohort (RM732) | open, small, not needed on the day | the report never matches it to the reader, which is right. Without a cohort name it would read "In the multi reference group" (`report_logic._score_reference_lines`): say people of several ancestries, as `module_prs.ancestry_people` does |
| 11 | How accurate a prediction model is, per outcome (`score_references` rows with `statistic: auc`, RM653 part 3; designed, not merged) | optional, later | `_score_reference_lines` reads `mean` and `sd` only, so such a row is left out, never misread. It could replace the README text our model section quotes today |

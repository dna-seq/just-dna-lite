# Gene-pair results against the CDC's reference people, 2026-12-28

Some medicine results come from a pair of gene versions (star alleles), one from each parent. This check asks whether
the app names the same pair as an independent reference for the same people.

- **Reference:** the consensus genotypes of the CDC's Genetic Testing Reference Materials programme (GeT-RM),
  consolidated table V4, https://www.cdc.gov/lab-quality/php/get-rm/reference-materials.html
- **Files:** public 1000 Genomes people, from the New York Genome Center's joint call of 3,202 genomes (GRCh38,
  28 October 2020), unphased, at the places the modules read. 101 people are in both.
- **Modules:** drug_response 0.2.2 (CYP2C19) and statin_response 0.3.9 (CYP2C9, SLCO1B1), as the production registry
  serves them. Each file went through the app's own normalization and phenotype caller.
- The comparison rules were written down before any result was looked at.

## Results

| gene | what is compared | people compared | agree | 95% interval | left out |
|---|---|---|---|---|---|
| CYP2C19 | the pair | 89 | 89 | 0.959 to 1.000 | 12 with a version the module does not know |
| CYP2C9 | the pair | 100 | 100 | 0.963 to 1.000 | 1 without a firm consensus |
| SLCO1B1 | copies of the change that weakens the transporter (rs4149056 C) | 87 | 87 | 0.958 to 1.000 | 1 without a firm consensus |

## CYP2C19 versions the module does not know

drug_response 0.2.2 knows *1, *2, *3, *4, *17 and *38. 12 of the 101 people carry another one. The table gives each
version's function as the CPIC database lists it (https://api.cpicpgx.org/v1/allele?genesymbol=eq.CYP2C19, read 2026-12-28).

| consensus | people | what the app says | consequence |
|---|---|---|---|
| *2/*35 | 5 | no result | *35 has no function: no result is given |
| *8/*17 | 2 | *1/*17 Rapid Metabolizer | *8 has no function: the result is too favourable |
| *1/*39 | 2 | *1/*1 Normal Metabolizer | *39 has uncertain function: read as *1 |
| *13/*17 | 1 | *1/*17 Rapid Metabolizer | *13 has normal function: the type is unaffected |
| *1/*9 | 1 | *1/*1 Normal Metabolizer | *9 has decreased function: the result is too favourable |
| *2/*15 | 1 | *1/*2 Intermediate Metabolizer | *15 has normal function: the type is unaffected |

**Three people get a result that is too favourable** (*8/*17 twice, *1/*9 once). They belong beside the agreement
figure wherever it is quoted: over everyone with a firm consensus, the app names the consensus pair for 89 of
101.

## SLCO1B1 needs care

The names of SLCO1B1 versions changed after the consensus was made, so the pair itself cannot be compared: the
consensus *1B is today's *37, and many newer versions were never tested for. Only the copies of rs4149056 are compared.
What the app then prints for the 87 people:

| label | people |
|---|---|
| label expected from the copies | 62 |
| no single label | 15 |
| another label, Decreased Function | 5 |
| another label, Indeterminate | 4 |
| another label, Increased Function | 1 |

"No single label" means that two pairs fit an unphased file and lead to different labels, and the app says so. The
people with another label carry versions named after the consensus, which it can neither confirm nor refute.

## Limits

- The consensus also rests on older assays with fixed panels of versions; agreement covers the versions those assays tested.
- A place without a record in the joint call was written as reference, because nobody of the 3,202 carries a change there.
  In a single person's own file such a place may also be unread.
- Deletions and copy numbers are not part of these three genes' panels, and no other gene was tested.
- APOE is not covered: no reference of this kind was found for it.

Every person's row is in `gene_pairs_getrm_2026-12-28.json`.

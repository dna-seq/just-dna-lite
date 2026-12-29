/** What a cohort lacks before `atLeast` of its samples can be analysed, or undefined when nothing is missing. In the
 * order a person meets them: samples to add, then genomes to download, then files taken away. Counting only the files on
 * this machine told the example cohort, whose two genomes were not downloaded yet, to add two samples (2026-12-28).
 * Reading a file is no step here: every analysis reads what is not read yet by itself. */
export type CohortNeed = { step: "add" | "download" | "restore"; words: string };

const genomes = (n: number) => (n === 1 ? "1 genome" : `${n} genomes`);

export function cohortNeeds(all: number, pending: number, gone: number, atLeast: number): CohortNeed | undefined {
  if (all < atLeast)
    return { step: "add", words: atLeast === 1 ? "Add samples first" : all === 1 ? "Add one more sample to compare" : "Add at least two samples to compare them" };
  if (all - pending - gone >= atLeast) return undefined;
  if (pending > 0) return { step: "download", words: `${genomes(pending)} of this cohort ${pending === 1 ? "is" : "are"} not on this machine yet` };
  return { step: "restore", words: `The ${gone === 1 ? "file of 1 sample is" : `files of ${gone} samples are`} no longer on this machine` };
}

/** The same as one sentence for a choice that is off, naming where the step is taken. */
export function needSentence(need: CohortNeed): string {
  const where = { add: "About cohort, Add samples", download: "Download on the About cohort tab", restore: "add the file again on the About cohort tab" }[need.step];
  return need.step === "add" ? `${need.words} (${where}).` : `${need.words}: ${where}.`;
}

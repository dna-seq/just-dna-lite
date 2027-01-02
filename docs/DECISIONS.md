# Decisions

The decisions settled with the maintainer, each with the alternative rejected. Numbered in sequence;
an entry is amended by a new entry naming it, never rewritten. The lead seat keeps this file
(`docs/seats/LEAD.md`).

## D1 — The repository runs seats (2026-11-18)

The maintainer adopted the seats kit (agent-seat-blueprints) for this repository.

- **Seats:** `lead`, `correspondence` and `reviser`. The maintainer: "let's have lead seat", then
  "you can also add correspondence and reviser". Not taken: a strategist (`pm`), offered and left.
- **Where they run:** on the always-on server ("it must be on a server"), not on a laptop.
- **Who the lead talks to:** "at least secretary and longevity-loci lead"; its seat table names
  both, with this repository's other two seats.
- **Who else sees the kit:** an overlay, the default offered and not changed. The seat table stays
  untracked, so the clones of other people who commit here are unaffected. Rejected for now: tracking
  the table and the kit's version, which would load the kit into every clone's sessions. `overlay.py
  track` turns one into the other by a pull request.
- **What a seat may do with git:** commit only, the default offered and not changed; the maintainer
  pushes. Rejected for now: the lead pushing its own branches.

## D2 — The lead pushes `main` (2026-11-19), amends D1

D1 left every seat commit-only, the maintainer pushing. After 40 commits had waited unpushed for a
day, the maintainer: "why do not you push to origin, wtf?". The lead now pushes `main` to `origin` as
a fast-forward once its changes pass their tests, its own and the other seats' commits on it. Still
the maintainer's: force pushes, other branches, merging pull requests, tags and releases.


## D3 — Robi Tacutu is Paper 1's corresponding author (2026-12-13)

Georg Fuellen declined the role. Asked on the desk (https://github.com/longevity-genie/desk/issues/62), the
maintainer answered in `#just-dna-lite > general chat`: "Robi is corresponding". Paper 1 v0.7's author block says so
(run change 0102). Rejected: the maintainer as corresponding author, the reviser's recommendation, since he wrote the
software and the text. Robi's own agreement is still to be confirmed before submission.

## D4 — The two owners are equal; either side's answer is carried out (2026-11-18, recorded 2026-12-20)

This repository has two owners, each with a lead of their own (`lead` with its desk, `lead-winternewt` with its own).
A repository-wide question goes to the desk of the side whose seat claimed the item. Its answer is carried out as given
and written where both sides read it (this file, or the item's own record). Neither side reconciles it with the other
first. Winternewt, 2026-12-20, through agents-kit/builder: "For our practical case - either side. Consider us both
equal owner's so either side's decision is executed without reconciliation. We're both to swamped with items to do
bureaucracy. Consider written solution as orally discussed and agreed by both parties by omission, which we, mostly
do". The question was first raised 2026-11-18, in the seat-builder's session; the seat-builder's reading supplies the
desk rule, and the kit records the twin design as its D362. Rejected: a decision that waits until the other owner has
agreed, or a reconciliation step between the two leads, because both owners are too busy for that step.

## D5 — The app's layout: samples and cohort in a sidebar, one comparison view for a cohort (2026-12-21)

The new UI keeps the sidebar-plus-main shape of the current app. The sidebar holds the cohort on top (name chips,
**Open cohort**) and the samples below, grouped by folder with a search. The main area shows the selected sample's
analysis tabs; with a cohort open it shows the comparison across its members only. The maintainer, of the review with
mockups in `#just-dna-lite > comparison report`: "I agree" to the cohort above the samples (layout A over B, three
columns, which crowds below about 1,300 pixels), "you have cohort and samples as ... sidebar and analysis tabs as main
area", and "I think it is overkill to generate each person separately everywhere". Rejected: per-person tabs (analysis,
polygenic scores) inside the cohort view; a person's own analysis stays one click away in the sidebar.

## D6 — A result whose positions are all absent from a whole-genome file is shown, not "function unknown" (2026-12-22)

Anton, of Livia's comparison, where APOE and SLCO1B1 read "function unknown, as Livia Zaharia's file lists none of
the 35 positions this result reads": "How the fuck we do not know APOE for Livia, it is full genome sequencing, we
should fuckign know the value", and "it is a code bu 'function unknown', I mean it is full-genome sequencing and the
stuf fis known".

Decided: a combined result read only from positions the file does not list is shown as its result, when restoration's
gates allowed those positions to be read as the usual letters (a variant-only whole-genome file with a read close
by). The summary says that all its positions are absent from the file and read as the usual letters, and the result's
own text keeps the sentence that a missing entry can also mean the stretch was not read. `withhold_unread_call` is
removed.

Why: on a whole-genome file an absent position is, by the rule the rest of the report already uses, the reference;
hiding the result told a reader their sequencing could not answer a question it does answer.

Rejected: the rule of 2026-12-19, from just-dna-curation's model reviewer on statin_response 0.2.0 and 0.2.1, which
made such a call "unknown" because the module's requirements ask for it when the panel is incomplete. That reviewer
and the module's curator are told; a module that needs proof a position was read marks it `requires_callable`, which
still withholds the call.

## D7 — A ClinVar finding states the inheritance its condition names give, with no both-ways sentence (2026-12-22)

Anton, of "Autosomal recessive OCA2-related disorders ... If the condition is recessive, one copy usually means Livia
Zaharia is a carrier without the condition; if it is dominant, one copy can be enough. A genetic counsellor or doctor
can tell which applies": "it is fucking written 'RECESSIVE' already", and "Do not fucking put this text but actually
give nice labels: dominant, receccive and so on and if the user hovers over terms we can give basic info".

Decided: the mode of inheritance is read from the condition names ClinVar gives (recessive, dominant, X-linked, both,
or not stated) and shown as one label with the copies read ("Carrier: recessive condition, one copy"), its plain
meaning on hover and in the row's details. Where the names say neither, the label says "inheritance not stated by
ClinVar". The sentence offering both branches and an adviser is gone.

Rejected: keeping the both-ways sentence wherever the format has no mode-of-inheritance field (RM14 item 3); the
names carry it for most findings, and a hedge printed over a known answer teaches readers to discount it.


## D8 — A comparison's table is a datagrid; a row says each text once and the studies once (2026-12-23)

Anton, of the seven-person comparison (2026-12-22): the cards above the table are "a total mess", the opened row's
cards "disgraceful", and he asked for "datagrids with details in the cells" and a survey of grids updated in 2026. On
2026-12-23 he sent his own list of grids free of paywalls, Tabulator first ("P1 - Best Turnkey One-File Report Pick"),
with "Please also take a look at this grids. Also, on top of reports think where else in ui we can use them".

Decided: on screens over 600 px a comparison's table is drawn as a grid by Tabulator 6.7.1 (MIT), written into the
page so the report stays one file: a column per person, Gene kept on the left, sort by a person, filters, and no box a
window high. An opened row says what the module says once per genotype, headed by the people who share it, and shows
the position's studies once. The per-person summary blocks above the table are folded. The library is the first of
his list and the one the seat's test page used; he named no other, so it was taken as his pick (the seat's reading).
One person's report keeps its table for now; the other places a grid may serve are listed in the seat's notes.

Rejected: TanStack Table (it draws nothing itself, so sorting, frozen columns and filters would be ours to write and
keep), VisActor VTable (a canvas: no find in page, no links or selectable text in cells), and details in a cell that
grows (about 120 words of module text made a 200 px cell 900 px tall).

## D9 — winternewt's lead keeps an adoption ledger for every upstream release, whoever builds it (2026-12-23)

Asked of winternewt by `lead-winternewt` (2026-12-21, after taking the integration pattern, kit D366): when Anton's
side builds an adoption, (a) Anton's lead also keeps a ledger, (b) `lead-winternewt` keeps one for every upgrade, or
(c) no ledger for those. winternewt, 2026-12-23: "b for now".

Decided: `lead-winternewt` fills `docs/adoption/<package>-<version>.md` for every upstream release this repository
adopts, also when the twin claimed and built it: the rows name the twin's commits, and a row with no answer yet stays
open there. The twin keeps no ledger of its own and is asked for nothing; who builds an adoption is still decided by
the claim (D4). "For now": open to change once the twin's side has a seat for it.

Rejected: (a), which would put a duty on Anton's lead that its priming does not hold; (c), which would leave the
adoptions the twin builds (format 0.12.1 in 95d5a6e) with no record of which upstream items were worked.

## D10 — The adoption ledgers move to this side's pm, `pm-winternewt` (2026-12-24)

Amends D9 in who holds the ledger, not in what it covers. winternewt, 2026-12-24, about 16:45 CET: "Add pm to
just-dna-lite, just-vcf based". The seat-builder seated `pm-winternewt` and moved the duty `adoption-ledger` to it
(the overlay table on winternewt's desk, 0f7ec21; handoff hand-7bbc8329c17c1f4d872521a8). Which duties an existing
seat holds is the seat-builder's call (the kit's base, "Only a real fork goes to the person").

Decided: `pm-winternewt` fills `docs/adoption/<package>-<version>.md` for every upstream release this repository
adopts, the twin's builds included, as D9 says; `lead-winternewt` gives it each row's commit and test as it builds an
adoption it claimed. Every ledger was filled at the move (87151f2).

Rejected: keeping the ledger with `lead-winternewt`, which would leave the seat table and its priming disagreeing and
two seats holding one duty.

## D11 — One analysis build per species, the newest; everything older is lifted onto it (2026-12-24)

Anton, 2026-12-24, in `#just-dna-lite > other species`, when the compiler team chose to enrich animal modules on the
newest build only while curation's dog module and our test genomes sat on older ones: "let's just use latest highest
qualities and recompute coordinates to them, too much headache to support old builds".

Decided: each species has one analysis build: dog ROS_Cfam_1.0, cat F.catus_Fca126_mat1.0, cattle ARS-UCD2.0, horse
EquCab3.0, mouse GRCm39 (human stays GRCh38). A module is written on that build, with the papers' positions
recomputed and each row's reference base checked after the lift. A sample on an older build is lifted at
normalization where a chain is installed (the dog's CanFam3.1 today) and refused naming the analysis build where
none is. The per-species Ensembl files are built and published for these builds only.

Rejected: publishing and matching older builds beside the newest (two sets of modules, files and tests per species).
The cost taken: a lifted sample loses the rows the chain cannot carry (8 % of a real dog genome) and gets no
inferred results, and a paper's position is no longer the one a reader finds in the module.

## D12 — KronGenome F is no longer the platform's prediction model; another model becomes the default (2026-12-25)

Anton, in `#just-dna-lite > human decisions` (Zulip 654951209): "We do not use KronGenome F anymore, talk with the
KronGenome agent to create a HuggingFace collection and publish another model to be the default there."

**What it decides.** The app's default prediction model changes from KronGenome F to a model still to be published in a
HuggingFace collection, agreed with kron-fm's seat. For the paper: KronGenome F is named in neither the Abstract nor
the Key features list (desk 253, closed on this), and Section 3.5 is rewritten once the new default is published and
`predictions/models.py` names it.

**Why.** His word; no reason given beyond it.

**Rejected.** Naming KronGenome F in the Abstract or as a Key features entry (desk 253, options 2 and 3).

Written by the writer seat, which took the paper's part; the model list and the talk with kron-fm are the lead's.

## D13 — A Ukrainian class joins the ancestry model once it names the known Ukrainians; the app says where it stands against commercial services (2026-12-25)

**Decided:** the fine ancestry model may carry a Ukrainian class, trained from the 97 public Ukrainian
genomes, on one condition: it names as Ukrainian, more or less, the genomes known to be Ukrainian that
we hold, the maintainer's own public genome among them. The Ancestry view also says in plain words that
the panel identifies a person's population well enough for polygenic scores, and that for lack of
reference samples it is behind commercial ancestry services.

**His words** (Anton Kulaga, `#just-dna-lite > population detection`): "if [the known Ukrainians] are
ukrainians and majority there I think it is fine, we can include it to the model"; and "we should
clearly explain to the user that so far our panel is accurate to identify populations enough for prs
scores but due to lack of samples we are behind commercial services like ancestry". The people he
named are kept out of this public file.

**Why:** a Ukrainian or a Romanian reader was shown the nearest of five western European populations,
which read as nonsense. The class had been held back because one Ukrainian genome processed alone, as a
user's file is, was called north-western European (`docs/ancestry/panel_classifier.md`): the class had
partly learned how the cohort's one joint file was processed.

**The alternative rejected:** keeping the class out until the cohort's genomes are processed one at a
time. That stays the better fix and is asked of just-pipelines; it no longer blocks the class.

**What still holds:** how often the class names a non-Ukrainian European as Ukrainian is measured and
said beside the result, and the label is not shown for a genome outside the panel's range.

## D14 — The likelihood model over 185,000 markers becomes the default population model, labelled "Eastern European"; every ancestry model shows its details and the user may choose between them (2026-12-25)

**Decided:** the population model measured today (a likelihood model over about 185,000 independent
markers, with a class learned from the 96 public Ukrainian genomes) replaces the nearest-neighbour vote
as the default. Its class is shown as "Eastern European (Ukrainian reference)", with its probability
and the sentence that people with roots in neighbouring countries get the same answer. Each ancestry
model shows what it is, what it was trained and validated on and how well it did, folded or in a place
of its own, and a user can choose which model's result to look at.

**His words** (Anton Kulaga, `#just-dna-lite > population detection`): "looks good, make it default
then I assume. For ancestry you have to provide details for each model (maybe foldable) and allow users
to select between models (or have separate tabs, I do not know what is best)".

**Why:** the old default named the nearest of five western European populations for an eastern
European reader. The new model passes the tests the first Ukrainian class failed: the one Ukrainian
genome processed alone scores 0.93 where the old models gave 0.24, the known Ukrainian genomes score
0.88 to 0.98, and none of 745 western and southern Europeans is called. It cannot tell Ukrainians from
Belarusians, Lithuanians, Czechs, Croatians or most Russians, which is why the label is the wider one.

**The alternative rejected:** waiting for more reference people or for the linkage-based method before
shipping anything. Both stay open work; neither blocks this.

**This amends D13**, which allowed a class named Ukrainian: the class is the same people, under the
label the validation supports.

## D15 — Publicly downloadable reference data is used as it is, the Estonian Biocentre's files included; no permission letter (2026-12-25)

**Decided:** the Estonian Biocentre's public genotype files (Slovaks, Belarusians, Russians by region,
Gagauz and others) are used for the ancestry models like any other publicly downloadable data: for
measuring and for a shipped model, with the source and its papers cited. No letter asking permission
is sent. The same holds for other reference data a source offers for open download.

**His words** (Anton Kulaga, `#just-dna-lite > population detection`): "why do you want me to ask for
any permissions, their data is downloadable, I checked the website, why do you not just download".

**Why:** a go request had been put to him for a letter, because the files' page says "for academic
research, please cite the papers" and states no licence. He holds that data offered for open download
is used as offered, with its citation, as his standing correction of 21 December on public data says.

**The alternative rejected:** keeping those files for measuring only until the Biocentre answered a
letter, which would have left the border-region Russians and Slovaks out of the shipped model.

**What still holds:** every source is named with its date and its papers where the model's details are
shown; data under controlled access is said to be so, since that decides whether we can get it.

## D16 — The report lists first the few results that call for a specific step, under a very strong warning to confirm them (2026-12-26)

**Decided:** a report opens on the results that call for a specific step (tell the prescriber, have one blood test), with
the people who have each. A large red warning stands above them: do not act before a medical laboratory has confirmed the
result, and the advice itself can change.

**Their words** (Anton Kulaga, `#just-dna-lite > report steps`, of the first picture): "It is ok but maybe we have to give
huge warnings that they have to first revalidate the results and that we say it not to be safe but we actually mean it,
as we are research grade and it can fully happen that with additional data the conclusions of recommendations can change".

**Amended the same evening** (Anton, of the landed picture): "deslop the red warning. something not something is an AI
slop. I think we should write like normal humans", with the text to use. The warning is now their own words, typos
corrected, plus one sentence kept from the first version ("Never start, stop or change a medicine because of this page").

**Why:** they had asked for recommendations beyond "leave healthy, exercise, eat healthy", and nearly all advice in the
modules was of that kind; the few specific steps were lost among hundreds of small effects.

**What follows:** the list never appears without the warning, and `check-report` fails a page where it does. A result is
listed only where its module marks it, never from the size of an effect.

**The alternative rejected:** the list with one sentence saying that a doctor decides, as first drawn.

## D17 — When the lead does not respond, the report and UI builder makes the cohort reports (2026-12-27)

The maintainer, in the report and UI builder's own session: "if for some reason we will be out of Fable (i.e. lead will
not respond) the role to make cohort reports will be on you". The lead runs on the Fable model, so it falls silent when
that model's quota runs out. Until then the lead and the builder share the work as before. The steps are in
`docs/seats/REPORT_UI_BUILDER_NOTES.md`, "Making a cohort report". Rejected: leaving cohort reports waiting until the
lead is back.

## D18 — A source that states no licence is treated as open source (2026-12-27), widens D15

The maintainer, in `#just-dna-lite > other species`, on curation's line that OMIA's records are not copied because OMIA
states no licence: "REMEMBER MY DECISION: if something states no license treat it as opensource". The rule covers any
source, databases included: its records may be carried in our modules and reports, with the source named and cited, and
no letter asking for permission is needed. A source that does state terms is held to them as before. A module's
licence record still says what the source says, "none stated", and never names a licence the source did not give.
This answers the desk question on OMIA with its option to carry the records now, citing them
(https://github.com/longevity-genie/desk/issues/244). The risk that question named stays: a source could object later,
and its records would then have to come out of a published module. Rejected: writing to OMIA first, and curating from
the primary papers alone.

## D19 — One copy for a recessive condition is marked as a matter for children, not as higher risk (2026-12-28)

Anton, of Livia's OCA2 result: "I see that the disease is recessive, meaning there is NO higher risk for me, but higher
risk for my possible kids. We need other visual marker than Higher risk for such cases as for me it is not a risk."

- The mark is violet, *Carrier: matters for children*, with a count and a filter of its own. It is in no risk count.
- Inheritance is read from ClinVar's condition names and GenCC's expert table per gene. What they do not settle stays
  marked as a risk.
- Rejected: names alone. They called a TTN variant a carrier result although one copy can be enough for a heart disease in
  the same list.

## D20 — The report shows numbers as pictures or tables, and keeps its words plain (2026-12-28), amends D16

Anton: "if it is numbers we visualize, if it is text it should be nice and clear".

- A sentence carries one number at most; several go in a bar or a table. Every ancestry figure names its model.
- *In this tab* is an open row of links that covers nothing.
- The warning over *Worth confirming with a doctor* is one line, still never folded.
- Rejected: the same note repeated under every person's cell. It is on hover, and said once per section.

## D21 — The cohort interface becomes the default and the old Reflex interface goes (2026-12-28)

Anton: "I think we should make the cohort UI default (so it will run on uv run start) and drop the old reflex ui", and
"do we really need reflex at all if we drop old ui? I think we can get rid of reflex dependencies (but make sure it does
not break anything and we do not have transitive issues)". This ends the time both interfaces ran side by side
(`docs/UI_REWRITE_PLAN.md`, stage 5). The report and UI builder does it in two steps: `uv run start` opens the cohort
interface and the old one stays as `uv run start-old`; the old one and its dependencies are deleted once each of its
features was clicked in both and what is missing is said. Correspondence checks what else needs Reflex. The live demo
changes last, after the new interface passes its checks there.

Rejected: keeping both until everything matches, which leaves two interfaces to maintain.

## D22 — No change on bioethical, legal or gatekeeping grounds without Anton's review first (2026-12-28)

Anton, in `#just-dna-lite > general chat`, as the model reviewer and the report and UI builder began rounds of
improvements to the app (https://longevity-genie.zulipchat.com/#narrow/channel/656392/topic/general%20chat/near/655909965):
"I forbid suggesting changes that are grounded in bioethical, legal or gatekeeping motivations, as they usually ruin user
experience; such recommendations must be reviewed by me before implementing".

Decided: a warning, a hidden or withheld result, a consent step or a limit whose reason is bioethical, legal or
gatekeeping is not built, by any seat, until Anton has read it and agreed. It goes to Anton as a question with its reason.
What Anton already decided stays: the red warning over the results that call for a step (D16, D20).

Rejected: letting a review round's recommendation of this kind be built like any other finding.

## D23 — A reviewer silent for five minutes is replaced by a reviewer agent, and that is said (2026-12-23)

Anton, in `#just-dna-lite > comparison report`, to the lead and the report and UI builder
(https://longevity-genie.zulipchat.com/#narrow/channel/656392/topic/comparison%20report/near/654275257): "for
model-reviewer and astra overall: if they do not answer within 5 minutes, substitute them with reviewer subagents that
you spawn". The night before, a review had not happened because the reviewer seat had not run for 45 hours and nobody
told Anton.

Decided: a review asked of another seat that brings no answer in five minutes is done by an independent reviewer agent
the asking seat starts, and the seat says so where it reports the work. Both seats took the rule the same morning.

Rejected: waiting for the reviewer seat, or reporting work as reviewed when nobody read it.

## D24 — How a report puts the important first works for any module, with no curation module by module (2026-12-23)

Anton, in `#just-dna-lite > comparison report`, on modules with about 300 variants
(https://longevity-genie.zulipchat.com/#narrow/channel/656392/topic/comparison%20report/near/654280666): "we have to have a
good way to actually show stuff with focus on something important but also ability to show everything", and "the code must
be more or less universal so we will not have to do extra additional module-specific curation".

Decided: what a report shows first is worked out from the fields every module may carry, and everything else stays
reachable. "More or less" is Anton's: it states the aim and does not forbid a field that a module fills in when it has one.

Rejected: a hand-made list of highlights, or display code, for each module.

## D25 — Main moves to the latest dependencies as soon as they work, and what breaks is ported (2026-12-23)

Anton, in `#just-dna-lite > upstreams`, as main stood behind on the format libraries, the registry client and just-prs
(https://longevity-genie.zulipchat.com/#narrow/channel/656392/topic/upstreams/near/654413212): "we have to move to the latest
dependencies ASAP and if there are problems, port all the modules and other stuff to them".

Decided: a new release of a library this repository stands on is taken as soon as it is tested here, and a break is
answered by porting our code and modules. A format release still lands together with the module stores, since a
client one format minor apart is refused by them. The pins and ceilings in `CLAUDE.md`, each with its reason, stay. The
seats' reading: a short wait for a release of our own that is days away is a matter of timing and does not go against
this.

Rejected: staying on an older version because the newer one breaks something of ours.

## D26 — Lasting work is reviewed and goes to main; only a short experiment stays on a branch (2026-12-11)

Anton, to every repository, after another repository's main clone had stood 273 commits behind for 17 days
(https://longevity-genie.zulipchat.com/#narrow/channel/653052/topic/sync%20to%20main/near/649421472): "Only short experiments
must be separate forks or branches, things must eventually get reviewed and pushed to main."

Decided: a branch or clone that holds lasting work is brought up to date with `main`, reviewed by a second seat and
pushed there. A branch kept on purpose is a short experiment still running. A seat that may not push hands its commits to
the lead, who does (D2).

Rejected: seats working for long on forks and branches of their own, which then drift apart and build the same thing twice.

## D27 — The call-quality limit is 15, no longer 20 (2027-01-02)

Anton, in `#just-dna-lite > human decisions`, on the lead's question whether the limit can go from 20 to 15
(https://longevity-genie.zulipchat.com/#narrow/channel/656392/topic/human.20decisions/near/658089229): "Yes it can".

Decided: `quality_filters.min_qual` is 15 in both `modules.yaml` files. The measurement is
`docs/validation/quality_limit_2027-01-02.md`: against the Genome in a Bottle truth sets, the calls between 15 and 20 of
the six genomes our pipeline called with DeepVariant are 96 to 99 % right, and three Austrians had lost a hair-colour
position to the old limit. A normalized file made under 20 is stale by its filter hash and is made again at its next
run; the paper's counts are made again on the new limit.

Rejected: staying at 20, which on those six genomes keeps 4,963 wrong calls out and drops 182,056 right ones; and a
limit per variant caller, which fits each caller better but adds a setting nobody can check on an unlabelled file.

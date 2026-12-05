# Overnight evaluation, 5 December 2026

The app now has a working file-first research workflow. Live checks verified all-year Open Evidence search, year-constrained search, original-file downloads, passage locations, caching, and preparation of a packet with full sources. Keyword retrieval alone did **not** consistently find a defensible answer to a specific argument. The failures below informed concrete fixes; this report does not claim an automated round-winning block writer.

## What was tested

The [protocol](EVALUATION_PROTOCOL.md) fixed a seed and sampled eight 2026 TOC disclosures from four strong teams, balancing affirmative and negative. The final was excluded because its broad strategy was exposed during initial research. Targets were read before generating two queries per task. Retrieval was frozen, hashed, and kept separate from opposing disclosures. Candidates came exclusively from downloaded Open Evidence 2025 files; target and opponent speech files were never candidate evidence.

The [public measurement manifest](benchmarks/2026-12-05.json) contains queries, source paths, hashes, counts, pair verification, and comparison results. Original documents and full candidate text remain in ignored local caches. The sampling-manifest SHA-256 is `447362b40c090c43abef6177ef414fd72b2ad051cb5cf35e2d1da790e7c527e7`.

Public team-selection provenance includes [Tennessee HR205](https://capitol.tn.gov/Bills/114/Bill/HR0205.pdf) and the [2026 TOC roundup](https://policydebatecentral.com/toc-2026-round-up-arctic/). Actual task selection and pairing used OpenCaselist round metadata. A matchup required reciprocal opponent identity, tournament, round, opposite side, and a downloadable disclosure. Public abbreviation order sometimes differs from the upstream team slug.

## Coverage and the year-filter failure

- Eight input files were collected; eight retrieval runs were frozen.
- Sixteen queries produced 28 eligible file selections, representing **25 distinct source hashes**. Every selected file parsed. Repeated selection of the same file is not an additional independent source.
- Per-case candidate libraries contained 2,198 sections in total, counting repeated source use across tasks. The frozen lists contained **72 sections**, rather than the maximum 80. Three entries duplicated another entry's text within their task.
- Four tasks had uniquely verified downloadable opponent files. Three comparisons completed. The fourth opposing-file import exceeded the legacy compatibility server's five-minute client deadline; it is not reported as a successful comparison. Four other tasks lacked a verified downloadable pair, so no opponent-comparison score is assigned.
- Fourteen of sixteen upstream searches reached the 100-record cap. This was a small, bounded retrieval exercise, not an exhaustive Open Evidence scrape.

Live inspection exposed a significant issue: specifying `openev-2025` returned mixed-year records. The benchmark explicitly filtered downloaded paths to `openev/2025/`, preventing later-year evidence from entering candidate libraries. However, other years crowded eligible files out of the provider's first 100 records. Consequently these frozen runs measure the **before-fix baseline**, not the final application's year-scoped coverage.

The product now sends an additional indexed constraint, `(keywords) AND year:2025`, and verifies the year in each original-file path. A live request with that constraint returned 100/100 files from 2025. All-years mode uses the `openev` collection and was live-verified across nine returned years. This implementation follows the upstream [search controller's documented fields and query construction](https://github.com/ashtarcommunications/caselist/blob/main/server/v1/controllers/search/getSearch.js); the live response, rather than an assumption about shard behavior, determines the regression check.

## Task findings

These are assistant assessments of selected evidence and arguments. They are not independent human judge ratings. Retrieval was reference-blind; subsequent discussion of the references is explicitly retrospective. No precision@5/10 or win-rate estimate is claimed: all 72 candidates have not received an independent, exhaustive rubric annotation.

| Task | Input and selected research focus | Frozen candidates | Finding |
| --- | --- | ---: | --- |
| 01 | Montgomery Bell SeJo, affirmative, round 1: Arctic biological defense and pandemic extinction | 10 | Rank 2, OhEigeartaigh 2025, and rank 3, Halstead 2020, provide natural-pandemic impact defense. Both retain qualifications; neither proves that Arctic disease risk is zero or that surveillance has no value. Other retrieved cards support disease risk. No downloadable opposing file was verified. |
| 02 | Glenbrook North CaRo, negative, octafinal: legal counterplans and DHS/Coast Guard politics | 10 | A human query-construction error searched passive takings when the actual liability mechanism was the Federal Tort Claims Act. Icebreaker politics sources also do not establish the state of a 2026 DHS legislative deal or a ground-station plan's political effect. This is not counted as evidence that the corpus lacks FTCA material. No opposing pair was verified. |
| 03 | Montgomery Bell SeJo, negative, round 4: capitalism and Putin instability | 10 | Costato 2025 and Ritchie 2024 supply conditional reform/decoupling answers to inevitable capitalist collapse. Ritchie's passage explicitly makes outcomes depend on action. Several Russia results instead support regime-fragility claims; a topical match does not reverse direction. No opposing pair was verified. |
| 04 | Westwood AnGu, affirmative, semifinal: Bering Strait routing, shipping, and supply-chain resilience | 10 | Broad supply-chain searches drifted into rare-earth files. Coonan 2020 raises residual search-and-rescue capacity concerns but does not itself prove that vessel routing cannot reduce accidents. The actual opposing file contains direct resilience, proliferation, energy-war, biodiversity, and fisheries answers that this bounded retrieval missed. |
| 05 | Montgomery Bell HoLi, negative, octafinal: central planning and executive action | 10 | Rank 1, Palmer 2015, presents an economic-calculation objection to central planning. Rank 10, Christenson 2015, explains political costs of unilateral action. These can support partial answers, subject to competing theory and applicability. They do not establish current bill-specific uniqueness. Two repeated excerpts waste ranking slots. No downloadable opposing file was available. |
| 06 | Glenbrook North CaRo, affirmative, round 4: passive takings, Stafford Act relief, and adaptation | 2 | Exact passive-takings search returned no indexed matches. The two Stafford Act passages concern federal/state funding and do not directly answer the liability mechanism. The actual opposing file used alternative actors, regulatory distinctions, and impact defense that the legal-keyword search did not recover. |
| 07 | Montgomery Bell HoLi, affirmative, round 5: Nordic deterrence and proliferation | 10 | Avey 2019 offers a competing geographic-deterrence model, with substantial limits when applied to newer Nordic defense agreements. Gjorv 2021 supplies a human-security critique of state-centric Arctic security; using it requires an explicit link and alternative rather than treating it as proof of inevitable war. The actual opponent used more tailored Arctic-war, Svalbard, and Norway-proliferation answers. |
| 08 | Westwood AnGu, negative, round 7: Solicitor General independence and Confucian ethics | 10 | Results wandered into plea bargaining, indigenous politics, and negative utilitarianism. Venkatesh 2025 can supply general utilitarian framework material, but arguments against negative utilitarianism do not automatically answer Confucian virtue ethics. Opponent comparison remains incomplete after the legacy import timeout. |

## Conditional judge-style comparison

**Shipping, task 04.** On the selected materials, the disclosed opponent has more responsive supply-chain defense: Pan 2025 and Drezner 2022 address resilience and adaptation rather than merely establishing that trade matters. The retrieved rare-earth dependency cards do not answer the shipping mechanism. A properly limited residual search-and-rescue argument might contest the size of the plan's benefit, but cannot substitute for the missing causal comparison. Pan's September 2025 publication also illustrates a temporal coverage limit of summer camp files; an exact match should not be expected if a source postdates the corpus.

**Adaptation, task 06.** The retrieved federalism/funding passages do not establish what the passive-takings rule does, whether it changes government incentives, or which institution can implement an alternative. The actual opposition addresses more of those questions through counterplans and distinctions, while separately contesting pandemic, fisheries, and social-collapse impacts. More legal-mechanism research is necessary before calling the retrieved material a competitive answer.

**Nordic deterrence, task 07.** A broad critique of securitization is a different strategy from the opponent's tailored no-war/no-proliferation defense. It could be developed into a framework argument, but requires linking Nordic defense cooperation to the source's account of human insecurity and explaining the alternative. A 2019 discussion of icebreaker investment cannot simply be relabeled as a current assessment of defense agreements after Ukraine. On the narrow proliferation question, the disclosed Norway-specific material is more directly responsive than the retrieved generic deterrence cards.

These comparisons do not reconstruct a ballot. Rebuttals, cross-examination, concessions, permutations, theory, time allocation, and judge preferences were not observed. No actual round winner is inferred from the files.

## Exact recovery versus functional answers

For each of the three completed comparisons, **zero frozen candidate sections shared a citation URL or an identical paragraph of at least 120 characters with the opposing file**. That is a conservative source/paragraph overlap result, not a semantic recall score. Equivalent arguments with different citations can still be useful, and an opponent's chosen card is not automatically correct.

The comparison script separately checks citation URLs and whitespace-normalized paragraph identity. It verifies that the retrieval hash predates reference collection. Dates, limits, the query-construction mistake, and the year-filter defect remain part of the result rather than being removed through resampling. Later improvements do not turn these consumed tasks into a new unseen holdout.

## Changes driven by the tests

1. Explicit year constraints and original-path checks prevent cross-year results from silently appearing in a year-specific file list.
2. Uploaded-case search suggestions preserve named legal mechanisms and expanded acronyms, including **Federal Tort Claims Act**, instead of searching a truncated sentence-length tag.
3. Identical excerpt text is consolidated across sources. Complete selected originals still travel with the handoff.
4. Longer bold card tags are recognized. A real 304-character tag had been left under the generic **1NC** heading. This was a labeling/boundary issue; the full original remained available.
5. The prompt distinguishes supporting evidence, answering evidence, mixed evidence, background, and irrelevant material; it requires mechanisms, scope checks, and an evidence-gap checklist. Uncited analytics and bare URLs cannot be treated as published cards.
6. Omitted/unsupported files are named in the packet and handoff. The drafting step is not told those sources were read.
7. Selections and the answer brief persist on the device. Cancellation and rate-limit waiting are tested. Original downloads remain byte-identical.

## Verification and practical limits

- The automated backend suite passed **41 tests** at the end of this implementation pass. Both browser workflows passed locally; the new workflow covers search without downloads, real locations in fixtures, unchanged ZIP contents, draft restoration, packet creation, caching, and mobile overflow.
- The Mac candidate at `b5a771ca623fb00f96e97c7a21e7fd67a5e84f4a` passed CI package build, strict signature validation, Launch Services startup, import, save, and export, alongside the backend and both browser workflows. The app remains ad-hoc signed, not notarized.
- On two cached real input documents, paragraph text was identical to the prior production parser. Measured extraction changed from **16.8292 to 0.3165 seconds** and **4.8519 to 0.2181 seconds**. This is a two-file measurement, not a universal speed guarantee.
- A live authenticated compatibility check verified the updated search/download/mentions/preparation routes using the existing local session. It found 75 matching passages in a real camp file and created a packet with four excerpts plus the byte-identical original. Cached and uncached timings are recorded separately in the manifest.
- Native Google Docs conversion, full-source links, and retry reuse are mock-tested. No real Google OAuth configuration was available in the local evaluation app, so a live Google export is **not verified** by this report.

The useful automation here is source discovery, preservation, locating passages, organizing a focused research job, and providing ChatGPT with the full sources and an explicit drafting brief. Choosing a warranted response and checking a finished block still requires reasoning and review.

# Open Evidence retrieval evaluation

Protocol version 1, fixed before reading the selected opponent response documents.

## What is being tested

Primary product goal: search Open Evidence across its collections and return individual source passages/cards with citations and original-file provenance. Uploaded team files supplement that corpus.

Evaluate retrieval separately from analysis. The application currently uses lexical retrieval and extraction, not a reasoning model. An assistant's subsequent argument analysis must not be reported as a capability of the keyword engine.

## Sampling

- Seed: **20261204**. Initial sample: eight tasks, one affirmative and one negative disclosure from each of four 2026 TOC semifinalist teams where available.
- Team pool: Montgomery Bell HoLi, Montgomery Bell SeJo, Glenbrook North CaRo, Westwood AnGu, identified from OpenCaselist's actual team and tournament round records. Public result provenance is retained in the research manifest. Different public sources can disagree; conflicts are recorded.
- Scope: completed 2025–26 high-school policy season (`hspolicy25`), TOC rounds with a downloadable source document. Exclude the final, whose broad strategy was already exposed during source discovery. Previously read round reports from other tournaments are excluded from the task pool.
- Draw from sorted round IDs with a seeded RNG, balancing four aff and four neg tasks and deduplicating physical matchups. Four tasks are development cases; four are reserved for one final holdout evaluation. Do not silently replace a difficult case.
- Resolve the actual opponent using round, side, reciprocal opponent metadata, and tournament identity. Label ambiguous or missing pairs unscorable. A school name match alone is insufficient.
- Identical target document hashes count as duplicate tasks. Report attrition; any replacement follows the pre-generated reserve order, not retrieval success.

## Blind sequence

1. Save the sampling manifest and hash before inspecting selected document contents.
2. Read the target team's document only. Identify the actual claims, mechanisms, and desired response direction. Aff documents are not automatically limited to a 1AC; neg files may include several positions.
3. Generate queries from target material only. Keep queries, timestamps, upstream responses, downloads, and source hashes. Use Open Evidence from 2025 or earlier for the primary corpus, prior to the April 2026 tournament. Do not index the target/opponent competition documents as candidate answers.
4. Freeze top-k retrieval results, full selected source text, source hashes, and the algorithm revision. Do not alter a frozen run after reading references.
5. Review candidate evidence against the target without an origin label identifying retrieval method. Then open the verified opponent document and compare the actual evidence/strategies, distinguishing shared camp evidence from copying the held-out speech document.
6. Improve the system using development cases only. Freeze the final implementation before revealing holdout references. Once inspected, a holdout is consumed and cannot be called unseen in a later iteration.

This is a reference-blind retrieval evaluation, not a claim that the evaluator has no background knowledge of debate or common strategies. Report any prior exposure to the sampled argument/round. Reviews produced by this assistant are model assessments, not independent human judge ratings.

## Measures

Report denominators and failures, not just successful examples:

- Source coverage: collections requested, upstream document matches, downloaded/parsed/unsupported/failed files, and cards actually searched. Upstream result caps and rate limits remain visible.
- Extraction fidelity: correct boundaries, identified citations, lost text, overlong sections, and whether exported quotations match source paragraphs.
- Retrieval: precision@5/10 by substantive relevance, at least one usable answer in top 10, reciprocal rank of first usable answer, latency to first card, and document/card duplication.
- Reference comparison: exact citation/card recovery separately from functional answer coverage. The opponent's actual choice is a comparison point, not an automatically correct gold answer.
- Argument coverage: which target claims received a supported response and which still need evidence, explanation, or a different strategy.

## Evidence review rubric

Each retrieved item receives an explicit role: supports target, answers target, mixed/conditional, background, irrelevant, or insufficient context. Judge support from the evidence body, not its tag alone.

Score 0–2 for each of direct responsiveness, an explicit warranted mechanism, applicable actor/geography/timeframe, source/citation traceability, and usable surrounding context (10 total). A high topical score does not count as an answer. A usable answer must have a supported response direction, a traceable citation, and no unresolved material scope mismatch.

Record the best case-specific counterargument, the weakest unsupported step, alternative interpretations, and what further research would change the assessment. Never create a citation or bridge a quotation gap with generated text.

## Judge-style comparison

Produce a conditional evidence/argument assessment with warrants and impact comparison. Do not claim to reconstruct a ballot or predict an actual round from speech documents alone: rebuttals, cross-examination, dropped arguments, theory, time allocation, and judge paradigm can determine a decision. Record actual published outcomes separately, where verified.

## Data handling

Download evidence only through authorized OpenCaselist access and respect its limits. Keep raw documents and full extracted text in ignored local caches, not a public Git corpus. Publish reproducible manifests, hashes, source links, queries, measurements, and original analysis. Do not commit account credentials, tokens, or a redistributed evidence corpus.

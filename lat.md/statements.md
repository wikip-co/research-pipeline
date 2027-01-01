# Private statement extraction

The private batch path in [[evals/section_batch.py#measure]] checks every quote against the normalized source before saving a review packet.

## No model suggestions

When the verified abstract yields no statements, [[evals/statements.py#abstract_lead]] may offer one source sentence. The title and closing sentence must identify a known item. An enzyme bearing its name is insufficient.

Run [[tests/test_statements.py#Statements]] after changing the subject or sentence rules. Compare [the experiment ledger](https://wikip-co.github.io/wikip-research-project/experiments/experiments/) with the new run.

## Reading priority

[[evals/statements.py#highlight]] ranks candidates for an initial reading list. Inspect the full list for missed background claims. A suspect abbreviation expansion remains visible outside the highlights.

The controller in [[lib/controller.py#check_source]] handles source eligibility before this path. Recheck the source when coverage or identity changes.

## Comparing reading lists

Use the reading options on a new private extraction. With no options the existing highlighting and wording stay in place.

For example, run `python3 evals/intake.py "$SNAPSHOT" "$NEW_RUN" --sections --ranking hybrid --clef required` with the configured environment and local services ready.

[[evals/shortlists.py#choose]] returns original ordinals. The desk sorts the highlights for display and saves against the original candidate. All suggestions remain available, including entries with expansion warnings.

| Ranking | Initial list |
| --- | --- |
| current | Existing highlights in source review order |
| position | Explicit abstract summaries first, then later passages within each section |
| clef | Descending local score for the source quotation |
| hybrid | Clef list followed by additional position selections |
| coverage | Alternate sections, starting with the highest priority passage in each |
| balanced | Reserve places for findings, qualifications and background within one budget |

Use `--limit` for one to 25 places per ranking. Position and Clef default to three each. Hybrid can show twice the chosen limit. Coverage uses a budget based on section count and pool size, with a ceiling of 25. A short paper may have fewer eligible suggestions. If a decision request fails, the interactive shortlist falls back to position for the whole paper and records the change. Offline comparison stops on missing scores.

Use `--cleanup` to try conservative wording edits. [[evals/shortlists.py#clean]] retains the earlier suggestion and flags unresolved references. Check any proposed expansion in context. This option also preserves candidate differences in subject, topic, wording and range during deduplication. A change in the pool requires a separate experiment.

Use `--recover-abstracts` to try [[evals/statements.py#archived_abstract]] on full texts. The registry helps locate boundaries near the beginning of the archive. Both ends must match after removing whitespace, with a compatible length and a close match inside. Only the archive supplies quote text and offsets. Ambiguous matches leave the normal parser in place.

## Independent comparison

Start from an ordered, unmodified section batch in a private directory.

Run `python3 evals/replication.py "$RUN" "$NEW_OUTPUT" --score --seed 1 --per-method-per-coverage 2` with local Clef ready. [[evals/replication.py#run]] validates the source receipts and selection counts. Keep the score files, method key, tasks and captures private. To replay without the model, copy just the numeric score files into a fresh output directory and omit `--score`.

Each method uses the same candidate pool. The first three current highlights, position and Clef lists have equal budgets. The union and adaptive coverage lists test the cost of extra reading. Counts of overlapping final abstract sentences measure structural reach. They cannot establish a correct paraphrase or an important finding.

[[evals/replication.py#stage]] assigns a single list to each selected article. The example requests two abstracts and two full papers for each method. Articles without candidates for every method are ineligible for human assignment and remain in the intake counts. List length can provide a clue to the method. Use the separate replication round in the review desk.

## Hierarchical topics

A subject proposes a page. Within it, the topic is the specific heading. The private review record can add up to three broader headings in `topic_parents`, in order from broad to narrow.

[[evals/topic_paths.py#normalize]] checks each label separately. A slash in a pathway name stays within the label. [[evals/topic_paths.py#outline]] combines shared ancestors without collapsing evidence. [[evals/topic_paths.py#suggest]] offers a few optional starting points from the title and passage. The editor chooses which headings to save. A laboratory mechanism alone cannot establish a human indication.

The mirror keeps paths separate within each subject. Historical records with a single topic remain valid. Editing a heading has no effect on the source range or article approval.

## Auditing omissions

Use `python3 evals/audit_empty.py "$RUN" "$NEW_AUDIT"` after the first pass with local Qwen ready. [[evals/audit_empty.py#audit]] inspects only verified empty cases and writes to a new private directory.

The diagnostic uses a separate instruction and up to three proposals per abstract. Inspect each proposal for subject relevance, fidelity, missing scope and counterevidence. Retain empty results in the original denominator. Do not add diagnostic entries to the masked sample or the live desk.

## A bounded second look

Use `--second-look` on a new private section batch. It includes structured abstract matching. [[evals/reading_checks.py#targets]] finds unrepresented closing or qualifying passages and other gaps when fewer than three distinct ranges are represented.

[[evals/reading_checks.py#recover]] asks Qwen once per eligible abstract for up to three sentence IDs with subject, topic and attribution. The source supplies the wording. The usual wording pass can still expand paper-defined abbreviations. Review the exact quotation, including any missing comparator and population context.

The retry requires a shared catalog term in the title, proposed subject and source sentence. [[evals/reading_checks.py#eligible]] screens some aims, methods and advice. This can miss new substances. Earlier candidates survive unavailable inference. Retry counts accompany the packet. The original single-sentence fallback still applies to an empty abstract result.

## Matched reading budgets

Try `--ranking balanced --limit 3 --clef required` in section intake. [[evals/shortlists.py#balanced]] prioritizes a thesis, a finding, a qualification and background within one budget. It defaults to four.

Pattern matches are cues for inspection. All candidates remain accessible. Keep the original comparison arms frozen.

The optional cleanup pass removes a trailing citation marker only when it occurs in the source markers. It can omit a trailing parenthesized p value when significance is stated. Check the earlier wording for lost detail.

Use `python3 evals/audit_reading.py "$RUN" "$NEW_DIRECTORY"` with the frozen input, score log and ranking receipts. [[evals/audit_reading.py#run]] compares three and four places per paper without model calls. Hybrid retains two separate three-place lists. The optional `--second-look` audit uses local Qwen and a page catalog. It stores additions separately and excludes them from the ranking comparison.

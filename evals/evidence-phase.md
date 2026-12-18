# Evidence-first drafting and optional title triage

Use the matching local branches of the coordinator, scraper, archiver, classifier, publisher and inference setup. Keep machine-specific env files, raw packets, article text, model logs and public link fragments outside Git. The normal writer remains the default. No timer is required.

## Run one dry draft

```bash
RESEARCH_DRAFT_MODE=evidence RESEARCH_CLEF_MODE=required research-test "$ARTICLE_URL"
```

A fresh run checks retractions, editorial notices and identity. The scraper can supply a PubMed PMCID associated with the same DOI. After an unavailable or incomplete capture, the controller can use that identifier with BioC and Europe PMC. Replays always use their saved archive. Neither a preview nor an unmatched archive will reach generation.

The new path chooses an existing page from a short, numbered list. It selects one or two outcomes from ranked contiguous passages and records the original text, offsets and hash. `RESEARCH_EVIDENCE_CHARS` controls the combined passage budget from 4,000 to 75,000 characters, default 18,000. It does not bound the whole prompt. The writer receives frozen records. A classification conflict allows one clarification. A prose validation error allows one correction without changing the target, outcome IDs or quotations. Conflicting source statistics stay on hold. The scraper and registry own the bibliography. Models supply no citation or archive URL.

Review the following files in the private artifact directory.

| File | What to check |
| --- | --- |
| `packet.json`, `verify.json` | Match the DOI, archive, full text and population. Check tables in the original. |
| `page.json`, `selection.json`, `records.json` | Check intervention, comparator, timing, formulation and any omitted null results. Statistics are copied tokens. Verify the links between each estimate and its outcome. |
| `draft.json`, `corrected.json` | Compare the proposed diff and validation errors. A corrected draft supersedes the first one. |
| `evidence.json`, `support.json`, `audit.json` | Inspect context, decision scores and every audit issue. The auditor uses a separate request to the same generator. |
| `trace.json`, `review.json` | Find the hold or compare the exact plan, source, base and diff hashes. A manifest records a candidate. Only an editor can approve publication. |

Use `research-test --reviewed "$DIR"` to recheck a validated candidate in dry mode. Fresh metadata, archive verification, duplicate checks, validation and review run again. Changed inputs that alter the approved manifest require a new review. The experimental path requires a reviewed run for remote publication. An approved editor can use `--reviewed` with `--publish`. That creates a draft PR.

## Optional public PDF copy

After verifying redistribution rights for that particular copy, an editor can add `--share-proton SHA256` to the reviewed publish command. This **publicly shares the PDF**. The digest must match the reviewed archive. The default folder is `/my-files/wikip-co/research`. Set `PROTON_DRIVE_REMOTE_ROOT` to choose another existing folder. Dry runs, replay, local commits and unattended generation never create links. HTML and structured extracts stay private. Public distribution of PDF files should follow inspection of the actual bytes including metadata.

The controller first checks open PRs for the source and target. The archiver snapshots the PDF under its hash, skips conflicting writes, downloads and hashes the remote bytes and requires a viewer link. The publisher rerenders and checks that only the copy line and its preceding line break changed. The publisher rechecks duplicate PRs and the complete new diff hash. Proton and GitHub have separate transactions. If the process fails after sharing begins, check the remote file and link status, local `proton.json` and GitHub before retrying. Do not print link fragments to logs. A link can exist without a PR.

## Title priority

```bash
RESEARCH_TRIAGE_BACKEND=nemotron RESEARCH_TRIAGE_FALLBACK=clef \
  research-autopilot --plan-only --dry-run --no-sync --max-per-run 1
```

This reads already running services. The optional title pass is off by default. It stably moves low scores to the end of the first 24 rows, with a configurable limit of 1 to 100. It keeps every row, never marks a paper processed and leaves the remaining tail unchanged. An unavailable model discards the whole partial ranking. If enabled, fallback retries with an already running Clef instance and its own threshold. Otherwise the original order survives. The local trace contains hashes and scores.

Set `RESEARCH_TRIAGE_START=1` for an actual batch on an idle workstation. This is ignored by plan-only and no-start modes. The launcher checks units and ports, starts the on-demand unit, ranks titles, stops its own unit, then starts Qwen. Externally managed Nemotron must finish before Qwen. Never co-load the two. Clef can coexist with Qwen. The title cutoffs do not apply to abstract, intervention or claim review.

## Reproduce the comparisons

Use distinct private directories. The retrospective shadow harness expects the original workspace ledger, content history, alert database, recovered article and private prior evaluation inputs. Run each model in isolation and use the same data snapshot.

```bash
python3 evals/shadow.py nemotron "$PRIOR" > "$PRIVATE/nemo.jsonl"
# Stop Nemotron, then start Clef before running the second command.
python3 evals/shadow.py clef "$PRIOR" > "$PRIVATE/clef.jsonl"
python3 evals/calibrate.py "$PRIVATE/nemo.jsonl" "$PRIVATE/clef.jsonl"
python3 evals/replay.py --out "$NEW" --mode evidence "$A/packet.json" "$B/packet.json"
python3 evals/summarize.py "$NEW" --labels "$PRIVATE/labels.json"
```

Label returned candidates by mode and case, for example `{"evidence":{"0":"accept","1":"revise"}}`. Use `reject` for unsuitable output. Total time per accepted diff includes failed attempts. Missing timings or unreviewed candidates suppress that metric. Score the original output before applying any fixes. An edited replay measures validation of that text only.

## December 15 evidence

The [initial comparison](decision-baseline.json) contains counts, latency and errors. There were 13 alert titles, three merged papers, a recovered full title, 22 additional validation titles and 14 claim checks. Candidate labels are AI editorial judgments. The seven deliberately altered claims include an obvious false cure claim. Those easy negatives do not measure sensitivity to nuanced overstatement.

- At 0.5, both models missed the journal-only alert for #51 and the merged #42. Recovering the full title for #51 helped but still left both below 0.5.
- The fitted midpoint used the highest off-topic score and weakest keep score among 15 development and merged examples. The incomplete journal-only title was excluded from fitting and retained for error reporting. Nemotron used 0.024253 and Clef 0.1513. Each aligned with 22 of 22 additional title judgments and 14 of 14 claim judgments. Both deprioritized the incomplete title. The small, selected sample supports ordering only.
- Eleven development replays with evidence-first drafting took 184.48 seconds. The two candidates included one acceptable trial summary and one pooled result missing an important subgroup exception. A later validator rejected the second. The four reviewed positive fixtures still passed. None of nine negative fixtures became candidates. One intentionally missing plan made the runner exit nonzero.
- Four additional live papers returned no first-pass candidates. A qualifier about a seven-day assessment resolved one duration hold on fixed replay. Another paper reported a significant effect alongside a confidence interval spanning zero. The remaining two were held on support. Changes informed by these cases need a fresh sample before promotion.
- The publisher now checks the association between a named estimate and its interval, a limited set of explicit subgroup exceptions, and endpoint-specific qualifications. Other interval formats and synonyms can still need manual adjudication. Do not infer equivalence or safety from a null result.

The older development runner recorded the environment-selected writer under its default arm. Use the explicit evidence mode for future runs. Cross-version timings include services, source checks and early exits. Do not interpret them as a paired comparison with the prior writer.

## Startup and handoff

The final unit used the same checkpoint with direct GPU placement, sequential weight loading, a 180-second deadline and a listener opened after warmup. The lab harness returned 36/36 functional, 11/11 difficult, 20/21 pipeline and 12/12 editorial notice cases. Each of the 53 paired shadow probabilities matched across the initial, direct and sequential configurations. The final single-question median was 304 ms, with p90 of 370 ms. Measured load time varied from about 39 to 110 seconds on the final unit. A previous configuration hit its 120-second startup deadline after switching models. Starting the service to prioritize a few titles costs more time than the per-request savings in this sample. A bounded batch verified that the service stopped before the generator started. A separate test exercised fallback to an already running Clef instance.

## December 15 follow-up

The frozen title set has 82 unique titles. Labels were assigned before scoring, using the title alone to decide which alerts to prioritize for Natural Healing. They are provisional AI editorial judgments. Keep the original alert snapshot private. The TSV contains row numbers, labels and hashes. A changed title stops the comparison. Run the following pair once per backend with the corresponding decision service running alone.

```bash
python3 evals/holdout.py "$BACKEND" "$SNAPSHOT" > "$PRIVATE/$BACKEND.titles"
python3 evals/contrasts.py "$BACKEND" > "$PRIVATE/$BACKEND.claims"
python3 evals/decision_metrics.py "$PRIVATE/clef.titles" "$PRIVATE/nemotron.titles"
python3 evals/decision_metrics.py "$PRIVATE/clef.claims" "$PRIVATE/nemotron.claims"
```

| Task | Model | Incorrectly accepted | Incorrectly rejected |
| --- | --- | ---: | ---: |
| Prioritize alert | Clef | 6/31 | 0/51 |
| Prioritize alert | Nemotron | 5/31 | 0/51 |
| Support synthetic claim | Clef | 1/12 | 1/12 |
| Support synthetic claim | Nemotron | 2/12 | 1/12 |

The existing title thresholds stayed fixed. Both models prioritized some exposure and commentary papers. Both interpreted absent safety reporting as an absence of adverse events in the synthetic contrasts. Nemotron also accepted an equivalence claim from a nonsignificant difference. Both rejected a baseline comparison that described falling scores as improvement. That label is debatable without a scale direction. Keep the raw results for comparison. Continue to use the title model only for ordering.

Two new acquisition batches contained 30 and 16 alerts. Browse ran on 26 of 46 and supplied the selected record eight times. The first pass verified 19 full texts and nine abstracts. Seven of these 28 records used Browse. Drafting was serial and separate from acquisition. A GPU interruption required a replacement run for one case. The resulting 28 drafts included one candidate, with both positive and null outcomes from an abstract. The 27 holds include four formatting failures subsequently fixed by removing a redundant heading prefix. Revalidation of those four checked source spans and rendering only.

The repaired direct PDF route recovered one additional full text. That paper and four targeted replays produced four candidates. An editor flagged an incorrect test acronym in one, now rejected by the validator. The other three passed a source comparison, including two abstract summaries. These replays informed changes and cannot be pooled with first attempts to estimate production yield. No new benchmark drafts were published. The separately approved publication covers earlier reviewed edits only.

An archive may now be a matching full capture, locally saved browser text or a separate hashed abstract. In the last case only that abstract supplies evidence. An evidence-first draft can retry once with a qualitative description, preserving the original result passages. Abstract and limited summaries disclose their coverage in the rendered citation. Recheck the exact draft before publication. Coverage, model scores and a successful build do not establish a claim's accuracy.

A subsequent end-to-end replay of the four formatting cases produced two candidates and two support holds. The original heading failure no longer appeared. The rodent review preserved both a primary and null outcome. The other candidate attached a general explanation of heterogeneity to a specific subgroup, which still warrants an edit. With overlapping development replays counted only once per paper, the seven distinct candidates split into five provisionally usable summaries and two needing changes. This is an editorial breakdown of selected candidates, not a production acceptance rate.

## Targeted recovery

For a completed eligible validation hold in a private intake folder, pass the original verified packet and the saved primary attempt. The output must be a new folder.

```bash
python3 evals/contributions.py "$CASE/input.json" "$NEW_DIR" --recover --from-hold "$CASE/trial" --extra 0
```

This mode validates the saved disposition, archive hash and article identity before trying a single alternate selection. It requires Clef. It cannot retry a candidate, another alternate, a source identity failure or a changed packet. Review any new result separately. Without `--from-hold`, the tool still generates a fresh primary proposal.

When a dry run has exhausted full-text options and the available abstract is incomplete, a known alert DOI and title can support one additional registry lookup. A unique MED record can supply missing text if Crossref has independently confirmed the journal article. Source conflicts still require review. The replacement abstract goes through normal archive, scope, citation and evidence checks.

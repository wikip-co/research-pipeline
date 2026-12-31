# research-pipeline

Coordinate retrieval, verification, writing and audit for one paper at a time. Private statement extraction has a separate output.

## Operating rule

Bind every suggestion to a verified source and a stable range in normalized text. Rank highlights separately from collecting statements. Retain null results and the experimental model.

Start at [[lib/controller.py#Job]]. See the [system handbook](https://wikip-co.github.io/wikip-research-project/) for handoffs and [component diagrams](https://github.com/wikip-co/research-pipeline/tree/main/docs/diagrams) for the local flow.

## Verification

Compare the same archived input before and after a parser change. A successful quote check cannot establish whether a paraphrase is accurate.

Follow [[tests/test_statements.py]] for the corresponding check or workflow.

## Source sections

Read the extraction guide before changing statement selection.

- [[statements]] — Private statement extraction, highlight ranking and regression cases.

## Explore

Trace one operation across the commands and the component diagrams.

- [[operation|From verified source to an editorial decision]]
- [[diagrams|Architecture and behavior]]
- [All components](https://wikip-co.github.io/wikip-research-project/repositories/)

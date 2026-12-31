# From verified source to an editorial decision

Choose the entry point according to the intended side effects.

[[bin/research-test]] drives a single test. [[bin/research-autopilot]] handles queue-level selection. Inspect the environment, content revision and policy inputs before either command. The project bootstrap clones sources. The separate [[scripts/bootstrap.sh]] installer can change tool installations and local configuration.

[[lib/controller.py#Job]] connects intake, archive verification, study classification and target discovery. Read the result action and disposition even after a successful process exit. A hold may be the intended outcome. An identity disagreement must be resolved before using the text.

## Troubleshooting and verification

Follow [[evals/intake.py#capture]] for a private capture and [[evals/section_batch.py#measure]] for suggestions.

Confirm DOI, archive hash, coverage, normalized quote and range before judging the proposed wording. Read [[statements]] for the ranking rules.

The page route checks findings in [[lib/findings.py]] and keeps the review binding in [[lib/review.py]]. Compare the exact base and proposed diff before approving any delivery. An edited quote, changed source or changed destination requires a new check.

See [[diagrams|the system views]] and [[lat|the component overview]].

# research-pipeline diagrams

Visual maps of both the controller/autopilot path and the private statement, glossary, taxonomy, and evaluation modules alongside [[operation|the operating guide]].

The [editable gallery](https://github.com/wikip-co/research-pipeline/tree/main/docs/diagrams) includes the editable specs, Mermaid sources, and TLA+ draft-path verification report.

## Architecture

End-to-end inputs, pre-scrape duplicate guard, archival, controller drafting, and private statement/glossary/taxonomy paths.

![research-pipeline Architecture](../docs/diagrams/architecture.png)

## Flow and failure paths

Pre-scrape `check-ref`, retraction and identity holds, drafting, quote verification, and publish vs hold exits.

![research-pipeline Flow and failure paths](../docs/diagrams/flow.png)

## Module dependencies

Code dependencies across `lib/` controller modules and `evals/` extraction, glossary, taxonomy, shortlist, and evaluation modules.

![research-pipeline Module dependencies](../docs/diagrams/modules.png)

## Command entry points

Shell launchers (`research-test`, `research-autopilot`) and Python evaluation/intake scripts with their outputs.

![research-pipeline Command entry points](../docs/diagrams/cli.png)

## State machine

Lifecycle of an article from intake and pre-scrape check through archival, verification, hold, or draft proposal.

![research-pipeline State machine](../docs/diagrams/lifecycle.png)

## Checked statechart

Bounded TLA+ model checking when a verified source can produce a reviewable candidate.

![research-pipeline Checked statechart](../docs/diagrams/statechart.png)

## Statement extraction

Trace each private statement from verified archive sections to a ranked review packet.

![research-pipeline Statement extraction](../docs/diagrams/sections.png)

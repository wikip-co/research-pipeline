# research-pipeline diagrams

The controller checks the source before drafting. The evaluation extractor and editorial desk keep private artifacts separate from publication receipts.

[Source entry point](../../lib/controller.py) · [Research atlas](https://agent.wikip.co/research-controller-and-repository-atlas/) · Reviewed December 31, 2026

[Architecture](#architecture) · [Flowchart](#flowchart) · [State machine](#state-machine) · [CLI architecture](#cli-architecture) · [Module map](#module-map) · [Checked statechart](#checked-statechart) · [Private statement extraction](#private-statement-extraction)

## Architecture

[![research-pipeline — Components and information flow](architecture.png)](architecture.svg)

[Open SVG](architecture.svg) · [Editable source](architecture.json)

## Flowchart

[![research-pipeline — Decisions in a single operation](flow.png)](flow.svg)

[Open SVG](flow.svg) · [Editable source](flow.mmd)

## Private statement extraction

Follow a [batch capture](../../evals/section_batch.py) into the [section extractor](../../evals/statements.py). Only a verified abstract with no surviving suggestions can offer one source lead. The closing sentence must name an item from the title and meet the wording checks. A matched quote establishes where the wording came from. Check that the proposed sentence still says what the source says.

[![Private statement extraction](sections.png)](sections.svg)

[Open SVG](sections.svg) · [Editable source](sections.mmd)

## State machine

[![research-pipeline — Events that change the lifecycle state](lifecycle.png)](lifecycle.svg)

[Open SVG](lifecycle.svg) · [Editable source](lifecycle.mmd)

## CLI architecture

[![research-pipeline — Entry points, clients and outputs](cli.png)](cli.svg)

[Open SVG](cli.svg) · [Editable source](cli.json)

## Module map

[![research-pipeline — Selected dependencies and file relationships](modules.png)](modules.svg)

[Open SVG](modules.svg) · [Editable source](modules.json)

## Checked statechart

[![research-pipeline — One bounded decision with explicit failure paths](statechart.png)](statechart.svg)

[Open SVG](statechart.svg) · [Editable source](statechart.mmd)

The DraftPath model only reaches “Return candidate” when the prerequisite (verifiedSource) and the final check both hold. It treats external results as inputs and omits process crashes and concurrent writers. TLC checks this abstraction. Run the code tests separately.

[TLA+ model](DraftPath.tla) · [Config](DraftPath.cfg) · [View](DraftPath.mjs) · [TLC report](verification.txt)

Generated with [diagram-generator](https://github.com/anthonyrussano/diagram-generator/tree/6d75738) using spec, Mermaid and the integrated statechart runtime.

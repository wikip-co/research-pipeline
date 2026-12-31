# research-pipeline diagrams

Follow [[operation|the operating guide]] alongside these views. The [editable gallery](https://github.com/wikip-co/research-pipeline/tree/main/docs/diagrams) includes the source models and verification notes.

## Architecture

Identify the inputs, local processing and external dependencies.

![research-pipeline Architecture](../docs/diagrams/architecture.png)

## Flow and failure paths

Follow a successful operation and its early exits.

![research-pipeline Flow and failure paths](../docs/diagrams/flow.png)

## Module dependencies

Locate the code responsible for each handoff.

![research-pipeline Module dependencies](../docs/diagrams/modules.png)

## Command entry points

Match the command or control to its implementation.

![research-pipeline Command entry points](../docs/diagrams/cli.png)

## State machine

Check when the operation can finish or require intervention.

![research-pipeline State machine](../docs/diagrams/lifecycle.png)

## Checked statechart

Inspect the modeled transitions alongside the bounded verification report.

![research-pipeline Checked statechart](../docs/diagrams/statechart.png)

## Statement extraction

Trace each suggestion from a verified source to a review packet.

![research-pipeline Statement extraction](../docs/diagrams/sections.png)

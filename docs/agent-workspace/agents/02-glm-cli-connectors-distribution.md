# Superseded — GLM V&V runbook

The former GLM command, connector and distribution implementation plan is superseded by the Sonnet-only production implementation model.

Use the active verification instructions here:

- [GLM API, CLI compatibility and distribution V&V](02-glm-contract-distribution-vv.md)
- [Sonnet 5.5 production implementation lead](05-sonnet-5-5-implementation-lead.md)
- [Budget and execution contract](../BUDGET-7-50-EXECUTION-PLAN.md)

GLM may write only contract tests, golden transcripts, packaging tests and CI test wiring in its reserved verification paths. It must not modify production CLI commands, connectors or installer logic.

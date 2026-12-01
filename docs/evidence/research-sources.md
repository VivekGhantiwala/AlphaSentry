# Evidence behind the README

| Question | Inspect locally |
|---|---|
| What was generated and scored? | The [evaluation summary](../assets/evaluation/evaluation-summary.json) records `generator`, `coverage`, `primary_run.metrics`, input hashes and the prior-return comparison. The [report](../evaluation-report.md) describes the selection rule and negative controls. |
| What uncertainty was estimated? | `primary_run.metrics.uncertainty` says inference was not estimated. `distributions` describes variation across generated fixtures, not a paired confidence interval. No minimum detectable effect is reported. |
| What does the demo image show? | The [capture manifest](../assets/demo/capture-manifest.json) identifies the synthetic source and image checks. The [walkthrough](../demo-script.md) gives the steps behind each screen. |
| Where do the verification counts come from? | The [metrics snapshot](metrics.json) states the test scopes, count definitions, source revision and working-tree provenance. Browser journeys are separate from unit tests. |

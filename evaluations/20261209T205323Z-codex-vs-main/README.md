# Codex skill and main agent evaluation

This paired batch ran all ten labeled emails once per backend. Both used the same
[dataset](../../email_dataset.csv), the original `message_text` input, the same
knowledge snapshot, and GPT-6 Luna at medium reasoning. Each backend had three
workers and the batches overlapped. `main` used the checked-out version, including
its local hard-line-break quote recovery patch. `codex-skill` used the checked-out
skill branch, which did not include that patch.

| Metric | Main | Codex skill |
| --- | ---: | ---: |
| Drafts produced | 10/10 | 10/10 |
| Request class exact match | 9/10 | 9/10 |
| Service set exact match | 9/10 | 9/10 |
| Both labels exact | 8/10 | 8/10 |
| Service micro F1 | 0.923 | 0.923 |
| Drafts marked reviewed by the agent | 9/10 | 9/10 |
| Runs with unaligned incoming evidence | 1/10 | 0/10 |
| Mean stage elapsed time | 35.5 s | 60.6 s |
| Median stage elapsed time | 31.0 s | 55.6 s |
| Total recorded cost estimate | $0.147 | $0.287 |
| Runs with complete cost records | 10/10 | 10/10 |
| Recorded web search calls | 7 | 11 |

Stage elapsed time measures from the first traced stage through the last.
Cost estimates use the existing repository estimator and the recorded API token
usage and web search calls. Agent review status comes from each workflow's own
review step. One pass over ten emails measures only this batch.

## Label mismatches

| Email | Field | Expected | Main | Codex skill |
| --- | --- | --- | --- | --- |
| 05 | Request class | Technical Support | Consulting Partner Referral | Consulting Partner Referral |
| 06 | Service | TeamCity Deployment and Migration | NaN | NaN |

On email 01, the main agent flagged its own promise to follow up with
quote and payment steps as unsupported. On email 10, the Codex agent could
not validate structured email facts after two attempts and continued from the
original email. Its review flagged an unsupported claim about when pricing is
discussed. Both workflows classified every email before drafting. The per-email
results retain review and evidence-alignment status.

The [historical full main evaluation](../20261209T202252Z-31e33ca/run_summary.csv)
records the earlier batch. The [patched rerun](../20261209T203028Z-31e33ca-patched-email-04/run_summary.csv)
covers email 04 only.

- [Per-email results](email_runs.csv)
- [Label metrics](label_metrics.csv)
- [Run summary](run_summary.csv)

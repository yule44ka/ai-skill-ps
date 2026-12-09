# Draft-only Codex skill evaluation

`codex-skill-pure` produced link-free drafts for all ten emails and matched
both baselines on request and service labels. It averaged 8.8 seconds less than
the original Codex skill per email. The main agent averaged the shortest time
and had the lowest recorded cost.

## Results

| Metric | Main agent | Original Codex skill | Draft-only Codex skill |
| --- | ---: | ---: | ---: |
| Emails with a completed draft | 10/10 | 10/10 | 10/10 |
| Request class exact match | 10/10 | 10/10 | 10/10 |
| Service set exact match | 10/10 | 10/10 | 10/10 |
| Both labels exact | 10/10 | 10/10 | 10/10 |
| Service micro F1 | 1.000 | 1.000 | 1.000 |
| Drafts marked ready by their own reviewer | 9/10 | 9/10 | 10/10 |
| Emails with a link in at least one draft | 2/10 | 2/10 | 0/10 |
| Emails with both original-language and English drafts | 1/10 | 1/10 | 1/10 |
| Runs with unaligned incoming evidence | 1/10 | 0/10 | 0/10 |
| Mean stage elapsed time | 35.5 s | 60.6 s | 51.8 s |
| Median stage elapsed time | 31.0 s | 55.6 s | 47.9 s |
| Total recorded cost estimate | $0.147 | $0.287 | $0.282 |
| Runs with complete cost records | 10/10 | 10/10 | 10/10 |
| Recorded web search calls | 7 | 11 | 12 |

The draft-only CLI printed one email for each of the nine English inquiries
and a German reply followed by an English version for email 04. All ten
outputs contained only the drafts and the English version heading where
applicable. The CLI cleaned up its working directory after each run. Email 03
directed the customer to the TeamCity Support page by name.

## Label revisions

The saved predictions were rescored after two dataset annotations were revised.
The agents were run once per email in the original batches.

| Email | Field | Original annotation | Revised annotation |
| --- | --- | --- | --- |
| 05 | Request class | Technical Support | Consulting Partner Referral |
| 06 | Service | TeamCity Deployment and Migration | No service match (`NaN`) |

Email 05 explicitly asks for a referral for new YouTrack workflows. Email 06
asks for a broader development-process audit and does not specify TeamCity work.
Every saved prediction matches both revised labels. The run summaries retain
the original `dataset_sha256` and record the revised `scoring_dataset_sha256`.

Email 05 went to the consulting partner directory in the draft-only reply.
Email 06 received a Professional Services discovery-call offer.

On emails 01 and 04, the draft-only workflow continued from the
original email after structured fact extraction failed.

## Method

The live batch ran `--codex-pure` on all ten original `message_text` values
from the [labeled dataset](../../data/email/email_dataset.csv), using the same knowledge
snapshot and GPT-6 Luna at medium reasoning. It used Codex CLI 0.174.0 and three
workers. The runner was the local `codex-skill-pure` working tree based on
`df1a1b1`. The aggregate CSV records a hash of the changed runner files and
workflow instructions.

The main and original Codex figures come from the earlier
[paired evaluation](../20261209T205323Z-codex-vs-main/README.md). Link and
language checks for those runs use their saved drafts. Each version ran once
per email. The draft-only batch ran separately, so timing and cost differences
are observations from these batches. Stage time spans the first through last
traced stage. Cost uses the repository estimator and recorded API usage.
Draft review status is the backend's own assessment. No independent quality
rating is included.

- [Per-email results](email_runs.csv)
- [Label metrics](label_metrics.csv)
- [Run summary](run_summary.csv)

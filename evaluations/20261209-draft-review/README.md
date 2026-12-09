# Draft review regression evaluation

The main agent, original Codex skill, and draft-only Codex skill each generated
and passed self-review on all ten emails. All 30 final reviews reported no
remaining material weaknesses.

| Metric | Main agent | Original Codex skill | Draft-only Codex skill |
| --- | ---: | ---: | ---: |
| Completed drafts | 10/10 | 10/10 | 10/10 |
| Drafts marked reviewed | 10/10 | 10/10 | 10/10 |
| Drafts requiring human review | 0/10 | 0/10 | 0/10 |
| Request class exact match | 10/10 | 10/10 | 10/10 |
| Service set exact match | 10/10 | 9/10 | 9/10 |
| Both labels exact | 10/10 | 9/10 | 9/10 |
| Link-free CLI output contract |  |  | 10/10 |

## Regression checks

The six final replies for emails 01 and 10 were inspected directly. For email
01, all three offered to discuss the workshop quote and payment questions
without committing to issue the quote or provide payment instructions. For
email 10, all three stated that free or equity-based work could not be
confirmed and avoided stating when pricing would be discussed.

All three completed email 07 after the shared validation change recovered
source line breaks in evidence quotes. Email 05 also passed in all three modes
after the shared instructions clarified how to address direct help and
referrals in the same reply.

Both Codex modes selected `Productivity with IntelliJ IDEA Workshop` on email 06.
The dataset expects `NaN` because the email asks about a broader process audit.
The catalog describes Integration Consulting for JetBrains tool workflows on
the IDEA offering page, which covers only part of the customer's request.
Self-review passed on these two drafts despite the service-label mismatch.

## Method

The final batch ran each mode once on all ten original `message_text` values
from the [dataset](../../data/email/email_dataset.csv). All three modes used the same
`codex-skill` working tree, knowledge snapshot, and GPT-6 Luna at medium
reasoning, with up to four workers per mode. The run summaries record the
baseline commit and a hash of the shared runner and workflow sources.

- [Per-email results](email_runs.csv)
- [Run summary](run_summary.csv)

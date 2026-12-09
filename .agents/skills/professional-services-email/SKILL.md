---
name: professional-services-email
description: Draft a first reply to an incoming JetBrains Professional Services email in the sender's language, with an English version if needed. Use when asked to compose the final email reply.
---

# Professional Services email

Run `.venv/bin/python -m ps_agent --codex EMAIL.txt` from the repository root using the API key described in the [repository setup](../../../README.md#setup-and-launch). Use a UTF-8 input file or standard input and preserve the original message. Supply `--subject` if the subject is missing from the input or `--company` when a public organization name or domain is known.

The runner uses [workflow stages and search rules](references/workflow.md), the shared [annotation guide](../../../data/email/email-labels.md), [knowledge snapshot](../../../data/professional-services/README.md), and [reply templates](../../../data/email/email-templates.md). The terminal reports the run directory and the locations of `final_email.txt` and `final_email_en.txt`. Return the finished reply in the sender's language and the English editing copy when it differs. Keep internal classification, research, evidence, and review artifacts out of the customer-facing response.

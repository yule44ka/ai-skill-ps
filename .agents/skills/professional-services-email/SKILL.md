---
name: professional-services-email
description: Draft a link-free first reply to an incoming JetBrains Professional Services email in the sender's language, with an English version if needed. Use when asked to compose the final email reply.
---

# Professional Services email

Run the headless workflow from the repository root with `python -m ps_agent --codex-pure EMAIL.txt` using the agent environment and API key described in the [repository setup](../../../README.md#run-the-codex-email-skill). Use a UTF-8 input file or standard input and preserve the original message. Supply `--subject` if the subject is missing from the input or `--company` when a public organization name or domain is known.

The runner uses [workflow stages and search rules](references/workflow.md), the shared [annotation guide](../../../data/email/email-labels.md), [knowledge snapshot](../../../data/professional-services/README.md), and [reply templates](../../../data/email/email-templates.md). It prints the finished reply in the sender's language, then a complete English version if the reply language is other than English. Return only those drafts, including their subjects and signatures. Keep classification, research, sources, and review internal.

Keep the drafts in plain text and omit URLs, hyperlinks, and citations. Refer customers to a verified team or channel by name when appropriate. This workflow produces drafts only.

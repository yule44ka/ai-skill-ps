---
name: professional-services-email
description: Classify incoming JetBrains Professional Services inquiries and draft evidence-backed first replies. Use when given a customer email to triage, match to the service catalog, or answer for the Professional Services team.
---

# Professional Services email

Run the headless workflow from the repository root with `python -m ps_agent --codex EMAIL.txt` using the agent environment and API key described in the [repository setup](../../../README.md#run-the-codex-email-skill). Use a UTF-8 input file or standard input and preserve the original message. Supply `--subject` if the subject is missing from the input or `--company` when a public organization name or domain is known.

The runner uses [workflow stages and search rules](references/workflow.md), the shared [annotation guide](../../../email-labels.md), [knowledge snapshot](../../../data/professional-services/README.md), and [reply templates](../../../email-templates.md). It prints the request class and service matches before generating the reply. Keep the labels visible separately from the customer-facing draft. Return the draft in the sender's language, the English editing copy when it differs, and the paths to the saved evidence and review. Use the saved review status to report any remaining material weaknesses.

This workflow produces drafts only.

# JetBrains Professional Services

[Browse the snapshot](data/professional-services/README.md) · [Service catalog (JSON)](data/professional-services/catalog.json) · [Source manifest](data/professional-services/manifest.json)

## Email dataset

Use the [annotation guide](email-labels.md) when labeling requests in the [email dataset](email_dataset.csv).

## Email replies

Use the [first-response email templates](email-templates.md) to draft replies to incoming requests.

## Set up the crawler

On macOS or Linux with Python 3.9 or later:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

## Refresh the snapshot

Set up the crawler and email agent environments, then run from the repository root:

```bash
.venv/bin/python scripts/refresh_ps.py
```

The crawler follows JetBrains sitemaps and links related to Professional Services. It resolves `jb.gg` redirects and opens service tabs in Chromium. It collects public English-language service pages, terms, linked downloads, and selected JetBrains publications.

## Snapshot layout

| Path inside `data/professional-services/` | Contents |
| --- | --- |
| `README.md` | Index of services, terms, and related publications |
| `overview.md`, `catalog.md`, `catalog.json` | Overview and catalog in Markdown and JSON |
| `services/` | One folder per service, with its description, named variants, and linked documents |
| `terms/current/`, `terms/archive/` | Current and historical terms, with original PDF and DOCX files next to their Markdown copies |
| `related/` | Related JetBrains publications |
| `manifest.json` | Source URLs, redirects, file paths, SHA-256 checksums, and unavailable links |

Markdown links point to local copies when available. External links, including quote forms, still open on JetBrains sites. Keep the original PDFs and DOCX files for visual layouts and legal wording. PDF Markdown uses the text layer and may omit information carried only by images or charts.

A successful refresh builds the local search index and publishes it alongside the
new snapshot. If downloading, parsing, indexing, or publishing fails, the crawler
exits with a nonzero status and preserves the previous snapshot and index.

## Run the email drafting agent

Use Python 3.12 and set `OPENAI_API_KEY` in the repository's `.env` file.
Install the agent's dependencies in a dedicated environment.

```bash
python3.12 -m venv .venv-llamaindex
.venv-llamaindex/bin/python -m pip install -r requirements-agent.txt
.venv-llamaindex/bin/python -m ps_agent /path/to/email.txt
```

To use the browser interface, run the local server from the repository root.

```bash
.venv-llamaindex/bin/python -m ps_agent.web
```

Open [the email reply interface](http://127.0.0.1:8765) and paste the incoming
email. Choose **Agent**, **Codex Skill**, or **Codex Skill (Draft Only)**, then
select **Generate reply**. The interface saves the method with the run and
uses it when syncing translations. For both Codex methods, see
[Run the Codex email skill](#run-the-codex-email-skill).

The incoming email is locked for the run. The request class and service matches
appear as soon as the workflow saves them, before the draft is ready. The
**Original** and **English** switches show the available language versions.
**Agent** and **Codex Skill** highlight selected phrases with explanations and
sources. **Codex Skill (Draft Only)** shows plain text in both panes and
produces a link-free reply, with an English reply switch for non-English drafts.
Language detection uses the current request. When it is in English, both views
reuse the source text and the same reply without a translation call. Quoted
history and signatures do not change the language of the current request.

Select **Edit reply** in either language, then **Sync languages** to carry the edits
to the other copy, translating only when needed. Sync saves both copies together in the
run's `synced_reply.json`. Evidence highlights on the reply apply to unchanged
passages from the generated draft. Select **Start over** to work on another email.
Reloading the page reopens the current run and its last saved reply. If automatic
review or revision cannot finish, the last draft that passed evidence and language
validation remains available with a review note. If English translation of the
incoming email fails, its original text, evidence, and both reply versions remain
available. A valid incoming translation remains available when some evidence
excerpts cannot be matched. Those highlights are shown only in the original view.

**Time spent** includes generation, sync attempts, and any translation recovery. **Est. API cost**
uses recorded token and web-search usage and the published [OpenAI API rates](https://developers.openai.com/api/docs/pricing).
The estimate can differ from billed costs. Older runs can show a partial estimate
when tool calls or sync usage were unavailable in their trace.

### Command-line input and run files

Pass a UTF-8 text email or use `-` to read it from standard input. Include the
original `Subject:` header or pass `--subject`. Use `--company` to supply a
public company name or domain when the sender's organization is hard to infer.

The agent uses GPT-6 Luna with medium reasoning effort. It researches the sender's
company through public web search when the organization can be identified, and
searches a saved LlamaIndex BM25 index of the Professional Services Markdown.
The first run initializes a missing index. Later runs load it from the Git-ignored
`data/professional-services/.knowledge-base/` directory. The refresh command builds
the replacement index automatically. To initialize the current snapshot before
drafting an email, run `.venv-llamaindex/bin/python -m ps_agent.knowledge`.
The model uses the retrieved excerpts, annotation guide, and reply templates to
draft and review a reply. Email text is sent to the OpenAI API for drafting. Company
web searches receive the public company name or domain as input.

Each run writes to a new Git-ignored directory under `.ps-agent-runs/`.

- `initial_email.txt` preserves the incoming email and `initial_email_en.txt`
  contains its English version. The `*-initial-email-alignment.json` artifact
  uses a shared ID for each original evidence quote and its English excerpt.
- `final_email.txt` contains the reply in the sender's language. The original
  subject is preserved when supplied.
- `final_email_en.txt` contains the English editing copy.
- Internal research, facts, analysis, candidate replies, labels, and review notes
  use English. Evidence quotes retain the sender's original wording, and names,
  source titles, and original subjects are preserved.
- `final_answer.json` aligns the two versions of each substantive reply statement
  and references their shared quote IDs, both excerpts, sources, and a concise
  rationale. It records the selected `incoming_highlights` and each marked reply
  statement's `highlight`. Reply offsets are relative to the statement. Check `review_status` and
  `remaining_weak_points` before using the draft.
- Numbered JSON files capture research, request analysis, labels, extracted facts,
  routing, drafting, and review. Company research records cited public organization
  facts. Email analysis classifies the request and filters unverifiable highlights.
  The `email-facts` stage extracts facts from the sender's message after saving the
  classification. The `fact-finalization` stage combines both sets and validates them against
  [Customer Request Facts](ps_agent/facts.schema.json). The separate `routing`
  stage then uses the request class to select PS, clarification, or non-PS.
  Email quotes use zero-based character offsets with an exclusive end when the
  quote occurs once. For public facts, `fact_sources.json` maps each fact ID to
  the supporting website links, and the research JSON retains the cited summary.
- `trace.jsonl` records stage timings, outcomes, and model metadata. Run files
  may contain customer details. The agent produces drafts only.

Run the agent tests with `.venv-llamaindex/bin/python -m unittest discover -s tests`.

## Run the Codex email skill

The [Professional Services email skill](.agents/skills/professional-services-email/SKILL.md)
uses the same local knowledge base, labels, routing, email templates, and review
stages. Both the browser and terminal use the Codex CLI with GPT-6 Luna and
medium reasoning. Install the agent's Python dependencies as above and make
sure `codex` is on your PATH. Use a current CLI with support for `codex exec --ephemeral`.

Set `CODEX_API_KEY` or `OPENAI_API_KEY` in your environment or in the repository's
Git-ignored `.env`. You can reuse an existing local key file with `--env-file`.
The runner supplies the key only to its isolated Codex processes. Your regular
Codex app and terminal login keep their existing authentication and quota.
These runs use API billing. See [Codex authentication for automation](https://developers.openai.com/codex/noninteractive#authenticate-in-automation).

```bash
.venv-llamaindex/bin/python -m ps_agent --codex-pure /path/to/email.txt
```

Use `-` for standard input. The existing `--subject` and `--company` options
also work with `--codex-pure`. The latter accepts a public company name or bare
domain. Codex uses live web search for public company and generic referral
topics. If it returns no verifiable source, the runner uses the original
agent's cited web search with the same API key. The email text is submitted to
the OpenAI API for classification and drafting.

The terminal prints the link-free reply after review, followed by an English
version if the reply uses another language. The runner uses a temporary
directory for its working evidence. To inspect classification, sources, and
review files with the original workflow, use `--codex`.

# JetBrains Professional Services Email Assistant

## TL;DR

This local app uses GPT-6 Luna and an indexed JetBrains knowledge base to classify customer emails, match them to Professional Services, and draft first replies in the sender's language. One interface lets you switch between Agent, Codex Skill, and Codex Skill (Draft Only). [Set up and launch the app](#setup-and-launch).

I chose **Agent** as the default. It had the best service-matching accuracy (**10/10**), the fastest average run (**33.9 seconds per email**), and the lowest estimated API cost (**$0.117 for the 10-email batch**). I can also customize its retrieval, routing, and review stages directly in Python. [Evaluation results](#evaluation).

## Dataset and knowledge base

I collected 10 test emails from the task description and labeled them by hand. The [email dataset](data/email/email_dataset.csv) preserves the supplied messages and records a primary request class and the set of matching services for each email. Nine messages are in English and one is in German. The [annotation guide](data/email/email-labels.md) defines the labels and uses `NaN` when there is no specific service match.

I wrote a [crawler and parser](scripts/refresh_ps.py) to build the [data/professional-services snapshot](data/professional-services/README.md) from public JetBrains sources. Playwright and Chromium open service tabs, Beautiful Soup and Markdownify convert HTML, and pdfplumber and Python's XML tools extract PDF and DOCX text. The snapshot contains service descriptions and variants, current and archived terms, linked downloads, and related publications. It retains original downloads alongside Markdown and records source URLs and checksums in the [manifest](data/professional-services/manifest.json).

## Implementation and model

I built the agent in Python 3.12. LlamaIndex splits source-linked Markdown into chunks and persists a local BM25 keyword index. Each lookup returns up to five source-linked excerpts per query. The index is cached by snapshot manifest hash under `data/professional-services/.knowledge-base/`; archived legal terms remain in the snapshot for reference.

The workflow identifies the current request and its language, retrieves service information, and optionally researches the sender's organization or a referral channel through public web search. It classifies the request, extracts and validates facts, and routes the draft to a Professional Services response, a clarification, or a reply outside Professional Services. Drafts use the [first-response templates](data/email/email-templates.md) and go through evidence and language validation and model self-review. Pydantic and JSON Schema validate structured outputs.

All three versions use **GPT-6 Luna** (`gpt-6-luna`) with **medium** reasoning effort. Agent calls the OpenAI Responses API through the Python SDK. Both skill versions run the [Professional Services Codex workflow](.agents/skills/professional-services-email/SKILL.md) through API-key-authenticated Codex CLI processes and reuse the Python workflow and index. Drafting submits the pasted email to OpenAI. Public searches use an organization name or domain or a generic referral topic.

## Setup and launch

Use macOS or Linux with Python 3.12. Install the Codex CLI on your `PATH` to use the two skill modes. The project was tested with Codex CLI 0.174.0.

From the repository root, run:

```bash
./scripts/setup.sh
cp -n .env.example .env
```

Setup installs the dependencies in `.venv` and builds or loads the index from the bundled snapshot. If Python 3.12 is installed under a different command, run `PS_PYTHON=/path/to/python3.12 ./scripts/setup.sh`. For an existing checkout with a Python 3.9 `.venv`, move that environment aside before running the script.

Set `OPENAI_API_KEY` in the Git-ignored `.env` file or export it in your shell. This key enables all three modes. To use a separate API key for the two Codex modes, also set `CODEX_API_KEY`.

```bash
.venv/bin/python -m ps_agent.web
```

Open [the Email Reply Assistant](http://127.0.0.1:8765). One local server serves all three versions. Stop it with `Ctrl+C` when running it in the foreground.

## Interface

The interface uses a Python HTTP server and a plain HTML, CSS, and JavaScript frontend. Paste an email, include its subject if available, choose a **Method**, and select **Generate reply**.

| Method | What the interface shows |
| --- | --- |
| **Agent** | Draft with clickable evidence highlights that explain selected phrases and cite sources. |
| **Codex Skill** | Draft and evidence highlights produced by the Codex CLI-backed workflow. |
| **Codex Skill (Draft Only)** | Link-free reply with plain text in both panes. |

The request class and service matches appear as soon as classification finishes. **Original** and **English** let you view the available language copies. For an English request the app reuses the same text. Use **Edit reply** and **Sync languages** to save an edit and update the other copy. The interface also shows elapsed time, estimated API cost, and draft review notes. Reloading restores the current run and its saved reply. Select **Start over** to enter a new email or switch methods.

### Screenshots

The drafting workspace shows the service match, run metrics, and evidence highlights for a TeamCity migration request.

![Agent workspace with the original TeamCity migration request and draft reply side by side](docs/screenshots/drafting-workspace.png)

<details>
<summary>View the evidence dialogs</summary>

Selecting a highlight in the incoming email opens a comment with its sources and the original excerpt.

![Incoming email evidence dialog with a company research comment, source links, and the original quote](docs/screenshots/incoming-email-evidence.png)

Selecting a highlight in the draft shows the service reference and the excerpts that support the proposed follow-up.

![Draft reply evidence dialog with the TeamCity service reference and supporting quotes](docs/screenshots/draft-reply-evidence.png)

</details>

## Evaluation

In the [final comparison](evaluations/20261209-draft-review/README.md), each mode processed the same 10 original `message_text` values once, using the same snapshot and model settings. The predictions were scored against the manual labels. Service exact match requires the entire set of predicted services to match, including empty sets for `NaN`. Joint exact match requires both the request class and service set to match.

| Metric | Agent | Codex Skill | Codex Skill (Draft Only) |
| --- | ---: | ---: | ---: |
| Completed drafts | 10/10 | 10/10 | 10/10 |
| Request class exact match | 10/10 | 10/10 | 10/10 |
| Service set exact match | 10/10 | 9/10 | 9/10 |
| Joint exact match | 10/10 | 9/10 | 9/10 |
| Passed model self-review | 10/10 | 10/10 | 10/10 |
| Mean elapsed time | 33.9 s | 86.3 s | 77.9 s |
| Total estimated API cost | $0.117 | $0.290 | $0.280 |

Both Codex modes selected the IntelliJ IDEA workshop for email 06, which asked for a broader development-process audit and was labeled with no specific service. Self-review measures the workflow's own review outcome. The accuracy, timing, and cost figures describe this batch of 10 examples. Costs are estimates from recorded tokens and web-search calls.

I built **Codex Skill (Draft Only)** because I suspected that generating evidence annotations for the incoming email and draft added time and API cost. I wanted a mode that returns a plain-text reply without displaying those annotations. The draft-only mode averaged **8.4 seconds less per email** and cost **about $0.01 less across the batch**. Both modes still generate evidence annotations internally, so these figures compare the complete workflows. Measuring the cost of the annotations themselves would require a run that skips generating them.

[Per-email results](evaluations/20261209-draft-review/email_runs.csv) · [Run summary](evaluations/20261209-draft-review/run_summary.csv)

## Repository layout and maintenance

| Path | Contents |
| --- | --- |
| `data/email/` | Task emails, manual labels, annotation guide, and reply templates |
| `data/professional-services/` | Published knowledge snapshot, service catalog, and source manifest |
| `ps_agent/` | Drafting workflows, retrieval, model schemas, and browser app |
| `scripts/` | Setup, snapshot crawler, and document parser |
| `evaluations/` | Saved per-email decisions and benchmark summaries |
| `tests/` | Unit and HTTP interface tests |

To refresh the snapshot, install Chromium through setup and run the crawler. A successful refresh publishes the new snapshot and its index together.

```bash
./scripts/setup.sh --with-crawler
.venv/bin/python scripts/refresh_ps.py
```

For terminal runs, use `.venv/bin/python -m ps_agent email.txt`, with `--codex` or `--codex-pure` to choose a skill. Use `-` for standard input. Browser runs and regular CLI runs save drafts, review artifacts, and traces under the Git-ignored `.ps-agent-runs/` directory. The draft-only CLI prints the reply and its English copy when applicable, then removes its temporary run files.

Run the tests with `.venv/bin/python -m unittest discover -s tests`.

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

Run from the repository root:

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

A successful refresh replaces the generated snapshot. If downloading, parsing, or publishing fails, the crawler exits with a nonzero status and preserves the previous snapshot.

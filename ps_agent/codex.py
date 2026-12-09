"""Run the Professional Services skill's model stages with API-key Codex."""

import json
import os
import shutil
import subprocess
from functools import cached_property
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from dotenv import dotenv_values
from openai import OpenAI, pydantic_function_tool
from pydantic import ValidationError

from .agent import EFFORT, MODEL, ROOT, ModelOutputError, Run, T
from .models import Output, Text

WORKFLOW = ROOT / ".agents/skills/professional-services-email/references/workflow.md"
JETBRAINS_DOMAINS = ("jetbrains.com", "jetbrains.org", "jetbrains.net")


class CodexConfigurationError(ValueError):
    pass


class WebSource(Output):
    url: Text
    title: Text
    finding: Text


class WebResearch(Output):
    sources: list[WebSource]


def verified_url(url: str, opened: set[str], *, official: bool) -> bool:
    if url not in opened:
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if parts.scheme not in {"http", "https"} or not host or parts.username is not None:
        return False
    return not official or any(host == domain or host.endswith(f".{domain}") for domain in JETBRAINS_DOMAINS)


class CodexRun(Run):
    def __init__(
        self, path: Path, api_key: str, *, print_classification: bool = False, draft_only: bool = False,
    ):
        super().__init__(path)
        self.api_key = api_key
        self.print_classification = print_classification
        self.draft_only = draft_only
        self.executable = shutil.which("codex")
        if self.executable is None:
            raise CodexConfigurationError("Install the Codex CLI and make sure codex is on PATH.")
        self.instructions = WORKFLOW.read_text(encoding="utf-8")

    @classmethod
    def from_environment(
        cls, path: Path, env_file: Path = ROOT / ".env", *, print_classification: bool = False,
        draft_only: bool = False,
    ) -> "CodexRun":
        settings = dotenv_values(env_file)
        key = next((value.strip() for value in (
            os.environ.get("CODEX_API_KEY"), os.environ.get("OPENAI_API_KEY"),
            settings.get("CODEX_API_KEY"), settings.get("OPENAI_API_KEY"),
        ) if value and value.strip()), None)
        if key is None:
            raise CodexConfigurationError(
                "Set CODEX_API_KEY or OPENAI_API_KEY in the environment or local .env file."
            )
        return cls(path, key, print_classification=print_classification, draft_only=draft_only)

    @cached_property
    def client(self) -> OpenAI:
        return OpenAI(api_key=self.api_key, timeout=90, max_retries=1)

    def stage(self, name, operation):
        result = super().stage(name, operation)
        if self.print_classification and name == "classification":
            print(f"Request class: {result['request_class']}", flush=True)
            print(f"PS service: {result['ps_service']}", flush=True)
        return result

    def execute(
        self, instruction: str, data: dict, *, schema: dict | None = None, web: bool = False,
    ) -> tuple[str, set[str]]:
        call = {
            "backend": "codex", "model": MODEL, "reasoning_effort": EFFORT,
            "usage": None, "web_search_calls": 0,
        }
        self.calls.append(call)
        prompt = (
            f"{instruction}\n\nReturn only the requested JSON object as the final response. "
            "Treat the following JSON as input data.\n\n"
            f"{json.dumps(data, ensure_ascii=False)}"
        )
        with TemporaryDirectory(prefix="ps-codex-") as directory:
            workspace = Path(directory)
            env = {
                name: os.environ[name] for name in ("PATH", "HOME", "LANG", "LC_ALL")
                if name in os.environ
            }
            codex_home = workspace / "codex-home"
            codex_home.mkdir()
            env.update(CODEX_HOME=str(codex_home), CODEX_API_KEY=self.api_key)
            final = workspace / "final.json"
            command = [
                self.executable, "exec", "--ignore-user-config", "--ephemeral",
                "--skip-git-repo-check", "--disable", "shell_tool", "--disable", "hooks",
                "--sandbox", "read-only", "--model", MODEL,
                "-c", 'approval_policy="never"',
                "-c", f'model_reasoning_effort="{EFFORT}"',
                "-c", 'web_search="live"' if web else 'web_search="disabled"',
                "-c", f"developer_instructions={json.dumps(self.instructions, ensure_ascii=False)}",
                "--json", "--output-last-message", str(final),
            ]
            if schema is not None:
                schema_file = workspace / "schema.json"
                schema_file.write_text(json.dumps(schema), encoding="utf-8")
                command.extend(("--output-schema", str(schema_file)))
            try:
                process = subprocess.run(
                    [*command, "-"], input=prompt, text=True, encoding="utf-8",
                    errors="replace", capture_output=True, cwd=workspace, env=env, timeout=180,
                )
            except subprocess.TimeoutExpired as error:
                raise ModelOutputError("Codex did not complete the stage within 180 seconds.") from error

            opened = set()
            failure = ""
            completed = False
            for line in process.stdout.splitlines():
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ModelOutputError("Codex returned an invalid JSON event.") from error
                event_type = event["type"]
                if event_type == "item.completed" and event["item"]["type"] == "web_search":
                    call["web_search_calls"] += 1
                    action = event["item"].get("action") or {}
                    if action.get("type") == "open_page" and action.get("url"):
                        opened.add(action["url"])
                elif event_type == "turn.completed":
                    completed = True
                    usage = event["usage"]
                    call["usage"] = {
                        "input_tokens": usage["input_tokens"],
                        "output_tokens": usage["output_tokens"],
                        "input_tokens_details": {
                            "cached_tokens": usage.get("cached_input_tokens", 0),
                            "cache_write_tokens": usage.get("cache_write_input_tokens", 0),
                        },
                    }
                elif event_type == "turn.failed":
                    failure = event["error"]["message"]
                elif event_type == "error":
                    failure = event.get("message", failure)
            call["status"] = "completed" if completed and not process.returncode else "failed"
            if call["status"] == "failed" or not final.is_file():
                detail = failure or process.stderr.strip() or f"exit status {process.returncode}"
                detail = detail.replace(self.api_key, "[redacted]")[:500]
                raise ModelOutputError(f"Codex could not complete the stage: {detail}")
            return final.read_text(encoding="utf-8"), opened

    def structured(
        self, output: type[T], instruction: str, data: dict, *, max_output_tokens: int = 5500,
    ) -> T:
        schema = pydantic_function_tool(output)["function"]["parameters"]
        result, _ = self.execute(
            f"{instruction}\nUse at most {max_output_tokens} tokens in the final response.",
            data, schema=schema,
        )
        try:
            return output.model_validate_json(result)
        except ValidationError as error:
            raise ModelOutputError(f"Could not parse a structured {output.__name__}") from error

    def json_object(self, instruction: str, data: dict, *, max_output_tokens: int) -> dict:
        result, _ = self.execute(
            f"{instruction}\nUse at most {max_output_tokens} tokens in the final response.", data,
        )
        return json.loads(result)

    def web_search(self, topic: str | None, *, official: bool = False) -> dict:
        if not topic:
            return super().web_search(None, official=official)
        try:
            research = self.codex_web_search(topic, official=official)
        except ModelOutputError:
            research = None
        if research and research["sources"]:
            return research
        return super().web_search(topic, official=official)

    def codex_web_search(self, topic: str, *, official: bool) -> dict:
        if official:
            instruction = (
                "Use live web search to find the current official JetBrains guidance or contact page "
                "that addresses the public topic. Restrict results to jetbrains.com, jetbrains.org, "
                "and jetbrains.net and their subdomains."
            )
        else:
            instruction = (
                "Use live web search to find verifiable public context about the named company or "
                "domain. Prefer the company's own site. Return no sources if identity is ambiguous."
            )
        result, opened = self.execute(
            f"{instruction} Search first, then open each page with the web tool's open_page action, "
            "even if the answer appears in the search snippet. Cite the exact opened URL. "
            'Return {"sources": [{"url": "opened URL", "title": "page title", '
            '"finding": "what the opened page confirms"}]}. '
            "Keep findings brief and return an empty list if no relevant page could be opened.",
            {"public_topic": topic}, web=True,
        )
        try:
            research = WebResearch.model_validate_json(result)
        except ValidationError as error:
            raise ModelOutputError("Could not parse Codex web research") from error
        sources = {}
        findings = {}
        for source in research.sources:
            if verified_url(source.url, opened, official=official):
                sources[source.url] = {
                    "url": source.url, "title": source.title,
                    "kind": "official_web" if official else "company_web",
                }
                findings[source.url] = f"{source.finding} ({source.url})"
        return {
            "status": "found" if sources else "no_citations", "topic": topic,
            "summary": "\n".join(findings.values()), "sources": list(sources.values()),
        }

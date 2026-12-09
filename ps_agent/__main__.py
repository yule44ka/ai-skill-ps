"""Run with python -m ps_agent EMAIL.txt."""

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import dotenv_values, load_dotenv
from openai import OpenAIError

from .agent import ROOT, Run, new_run_path, reply_subject, run_agent
from .codex import CodexRun


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft a Professional Services email reply.")
    parser.add_argument("email", help="UTF-8 email text file, or - for standard input")
    parser.add_argument("--subject", help="Original email subject (overrides the input header)")
    parser.add_argument("--company", help="Public company name or bare domain for web research")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--codex", action="store_true", help="Run the API-key Codex skill")
    mode.add_argument(
        "--codex-pure", action="store_true", help="Print only link-free Codex email drafts",
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env", help="Local API key file")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read() if args.email == "-" else Path(args.email).read_bytes()
        email = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    if not email.strip():
        parser.error("Email text is empty.")
    if args.subject and len(args.subject.splitlines()) != 1:
        parser.error("The subject must be a single line.")
    subject, preserve_subject = reply_subject(email, args.subject)
    if args.codex or args.codex_pure:
        settings = dotenv_values(args.env_file)
        key = next((value.strip() for value in (
            os.environ.get("CODEX_API_KEY"), os.environ.get("OPENAI_API_KEY"),
            settings.get("CODEX_API_KEY"), settings.get("OPENAI_API_KEY"),
        ) if value and value.strip()), None)
        if key is None:
            parser.error("Set CODEX_API_KEY or OPENAI_API_KEY in the environment or local .env file.")
    else:
        load_dotenv(args.env_file)
    try:
        if args.codex_pure:
            with TemporaryDirectory(prefix="ps-codex-draft-") as directory:
                path = Path(directory)
                run = CodexRun(path, key, draft_only=True)
                run_agent(run, email, subject, args.company, preserve_subject=preserve_subject)
                evidence = json.loads((path / "final_answer.json").read_text(encoding="utf-8"))
                print((path / "final_email.txt").read_text(encoding="utf-8"), end="")
                if evidence["reply_translation_status"] == "translated":
                    print("\nEnglish version\n")
                    print((path / "final_email_en.txt").read_text(encoding="utf-8"), end="")
            return 0
        path = new_run_path()
        print(f"Local run: {path}", flush=True)
        run = CodexRun(path, key) if args.codex else Run(path)
        run_agent(run, email, subject, args.company, preserve_subject=preserve_subject)
    except (OSError, ValueError, OpenAIError) as error:
        print(f"Email draft failed: {error}", file=sys.stderr)
        return 1
    print(f"Original incoming email: {path / 'initial_email.txt'}")
    english_copy = path / "initial_email_en.txt"
    if english_copy.exists():
        print(f"Incoming email in English: {english_copy}")
    else:
        print("English translation of the incoming email is unavailable.")
    if args.codex:
        print()
        print((path / "final_email.txt").read_text(encoding="utf-8"), end="\n")
    print(f"Final email: {path / 'final_email.txt'}")
    print(f"English editing copy: {path / 'final_email_en.txt'}")
    print(f"Answer evidence: {path / 'final_answer.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Run with python -m ps_agent EMAIL.txt."""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAIError

from .agent import ROOT, Run, new_run_path, reply_subject, run_agent


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft a Professional Services email reply.")
    parser.add_argument("email", help="UTF-8 email text file, or - for standard input")
    parser.add_argument("--subject", help="Original email subject (overrides the input header)")
    parser.add_argument("--company", help="Public company name or bare domain for web research")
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
    load_dotenv(ROOT / ".env")
    path = new_run_path()
    print(f"Local run: {path}", flush=True)
    try:
        run_agent(Run(path), email, subject, args.company, preserve_subject=preserve_subject)
    except (OSError, ValueError, OpenAIError) as error:
        print(f"Email draft failed: {error}", file=sys.stderr)
        return 1
    print(f"Original incoming email: {path / 'initial_email.txt'}")
    english_copy = path / "initial_email_en.txt"
    if english_copy.exists():
        print(f"Incoming email in English: {english_copy}")
    else:
        print("English translation of the incoming email is unavailable.")
    print(f"Final email: {path / 'final_email.txt'}")
    print(f"English editing copy: {path / 'final_email_en.txt'}")
    print(f"Answer evidence: {path / 'final_answer.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

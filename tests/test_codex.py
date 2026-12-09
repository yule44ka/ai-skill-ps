import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ps_agent.__main__ import main
from ps_agent.codex import CodexRun


class CodexRunTests(unittest.TestCase):
    def test_draft_only_cli_prints_only_the_requested_versions_and_cleans_up(self):
        for translated in (False, True):
            with self.subTest(translated=translated):
                def fake_agent(run, email, subject, company, *, preserve_subject):
                    self.assertTrue(run.draft_only)
                    self.assertEqual(email, "Please help with TeamCity.")
                    self.assertEqual(subject, "Re: TeamCity")
                    run.stage("classification", lambda: {
                        "request_class": "Technical Support", "ps_service": "NaN",
                    })
                    original = "Bonjour,\n" if translated else "Hi,\n"
                    (run.path / "final_email.txt").write_text(original, encoding="utf-8")
                    (run.path / "final_email_en.txt").write_text("Hi,\n", encoding="utf-8")
                    run.save("final_answer", {
                        "reply_translation_status": "translated" if translated else "not_needed",
                    })

                with (
                    tempfile.TemporaryDirectory() as directory,
                    patch.dict(os.environ, {"CODEX_API_KEY": "test-key"}),
                    patch("ps_agent.codex.shutil.which", return_value="/test/codex"),
                    patch("ps_agent.__main__.run_agent", side_effect=fake_agent) as workflow,
                    redirect_stdout(io.StringIO()) as stdout,
                ):
                    email = Path(directory) / "email.txt"
                    email.write_text("Please help with TeamCity.", encoding="utf-8")
                    with patch("sys.argv", [
                        "ps_agent", "--codex-pure", "--subject", "TeamCity", str(email),
                    ]):
                        self.assertEqual(main(), 0)
                    self.assertFalse(workflow.call_args.args[0].path.exists())
                expected = "Bonjour,\n\nEnglish version\n\nHi,\n" if translated else "Hi,\n"
                self.assertEqual(stdout.getvalue(), expected)

    def test_api_key_is_isolated_and_referrals_require_opened_official_urls(self):
        official = "https://www.jetbrains.com/teamcity/support/"
        lookalike = "https://jetbrains.com.example.org/support/"
        unopened = "https://www.jetbrains.com/other/"

        def fake_exec(command, *, cwd, env, input, **options):
            self.assertEqual(env["CODEX_API_KEY"], "test-key")
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertTrue(Path(env["CODEX_HOME"]).is_dir())
            self.assertEqual(Path(env["CODEX_HOME"]).parent, cwd)
            self.assertNotEqual(env["CODEX_HOME"], os.environ["CODEX_HOME"])
            self.assertNotIn("test-key", command)
            self.assertIn('web_search="live"', command)
            self.assertIn('model_reasoning_effort="medium"', command)
            self.assertIn("gpt-6-luna", command)
            self.assertIn('"public_topic": "TeamCity support"', input)

            final = Path(command[command.index("--output-last-message") + 1])
            final.write_text(json.dumps({
                "sources": [
                    {"url": url, "title": "Support", "finding": finding}
                    for url, finding in (
                        (official, "TeamCity support options"),
                        (lookalike, "Untrusted finding"),
                        (unopened, "Unopened finding"),
                    )
                ]
            }), encoding="utf-8")
            events = [{
                "type": "item.completed",
                "item": {"type": "web_search", "action": {"type": "open_page", "url": url}},
            } for url in (official, lookalike)]
            events.append({
                "type": "turn.completed",
                "usage": {"input_tokens": 10, "output_tokens": 5},
            })
            return subprocess.CompletedProcess(command, 0, "\n".join(map(json.dumps, events)), "")

        with (
            tempfile.TemporaryDirectory() as path,
            patch.dict(os.environ, {"CODEX_HOME": "/regular-session", "OPENAI_API_KEY": "other-key"}),
            patch("ps_agent.codex.shutil.which", return_value="/test/codex"),
            patch("ps_agent.codex.subprocess.run", side_effect=fake_exec),
        ):
            run = CodexRun(Path(path), "test-key")
            report = run.web_search("TeamCity support", official=True)
            self.assertEqual(os.environ["CODEX_HOME"], "/regular-session")
            self.assertEqual(os.environ["OPENAI_API_KEY"], "other-key")

        self.assertEqual([source["url"] for source in report["sources"]], [official])
        self.assertEqual(report["summary"], f"TeamCity support options ({official})")
        self.assertEqual(run.calls[0]["web_search_calls"], 2)

    def test_web_search_uses_cited_fallback_when_codex_cannot_verify_a_source(self):
        cited = {
            "status": "found",
            "sources": [{"url": "https://www.jetbrains.com/teamcity/support/"}],
        }
        with (
            tempfile.TemporaryDirectory() as path,
            patch("ps_agent.codex.shutil.which", return_value="/test/codex"),
            patch.object(CodexRun, "codex_web_search", return_value={"sources": []}),
            patch("ps_agent.agent.Run.web_search", return_value=cited) as fallback,
        ):
            run = CodexRun(Path(path), "test-key")
            self.assertEqual(run.web_search("TeamCity support", official=True), cited)
            fallback.assert_called_once_with("TeamCity support", official=True)


if __name__ == "__main__":
    unittest.main()

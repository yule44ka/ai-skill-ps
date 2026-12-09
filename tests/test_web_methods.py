import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from ps_agent import web


class WebMethodTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runs = Path(directory.name)

        def new_run_path():
            return Path(tempfile.mkdtemp(prefix="run-", dir=self.runs))

        for replacement in (
            patch.object(web, "RUNS", self.runs),
            patch.object(web, "new_run_path", side_effect=new_run_path),
            patch.object(web.Handler, "log_message"),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

        self.server = web.DraftServer(("127.0.0.1", 0))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.worker.shutdown)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            if body is None:
                connection.request(method, path)
            else:
                connection.request(method, path, json.dumps(body), {"Content-Type": "application/json"})
            result = connection.getresponse()
            return result.status, json.loads(result.read())
        finally:
            connection.close()

    def test_selected_backend_is_saved_and_classification_is_visible_while_drafting(self):
        classification_ready = threading.Event()
        finish = threading.Event()
        classification = {"request_class": "Needs Clarification", "ps_services": []}

        def write_classification(run, *args, **kwargs):
            run.save("05-classification", classification)
            classification_ready.set()
            finish.wait(5)

        with (
            patch.object(web.CodexRun, "from_environment", side_effect=web.Run) as skill,
            patch.object(web, "run_agent", side_effect=write_classification),
        ):
            try:
                status, result = self.request("POST", "/api/runs", {"email": "Email", "method": "skill"})
                self.assertEqual(status, 202)
                self.assertTrue(classification_ready.wait(5))
                path = self.runs / result["run_id"]
                skill.assert_called_once_with(path)
                status, saved = self.request("GET", f"/api/runs/{path.name}")
                self.assertEqual(status, 200)
                self.assertEqual(saved["status"], "generating")
                self.assertEqual(saved["method"], "skill")
                self.assertEqual(saved["classification"], classification)
            finally:
                finish.set()

    def test_default_and_invalid_methods(self):
        with patch.object(self.server, "generate"):
            status, result = self.request("POST", "/api/runs", {"email": "Email"})
            self.assertEqual(status, 202)
            self.assertEqual(web.generation_method(self.runs / result["run_id"]), "agent")
            self.assertEqual(web.generation_method(self.runs), "agent")
        status, _ = self.request("POST", "/api/runs", {"email": "Email", "method": "unknown"})
        self.assertEqual(status, 400)
        self.assertEqual(len(list(self.runs.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()

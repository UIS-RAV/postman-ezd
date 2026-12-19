import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import sd_allure as report


class ApiReportTests(unittest.TestCase):
    def test_results_and_redaction(self):
        rows = [{"case": tc, "case__summary": "Test"} for tc in (4862, 4863, 4864)]
        records = {
            "4862": {"outcome": "PASS", "http": 200, "passed": 3, "total": 3,
                     "requests": [{"method": "GET", "endpoint": "lista-spraw",
                                   "parameters": ["jrwa", "ezdtoken"], "body": "PRIVATE",
                                   "http": 200, "code": 200, "count": 4, "ms": 100}]},
            "4863": {"outcome": "FAIL", "http": 400, "passed": 0, "total": 1,
                     "checks": [{"endpoint": "lista-spraw", "name": "HTTP 200", "passed": False}]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "batch"
            report.write_results(directory, 53, rows, records)
            results = {r["status"]: r for r in
                       (json.loads(p.read_bytes()) for p in directory.glob("*-result.json"))}
            self.assertEqual(set(results), {"passed", "failed", "broken"})
            self.assertIn("otrzymany 400", results["failed"]["statusDetails"]["message"])
            self.assertEqual(results["failed"]["steps"][0]["status"], "failed")
            data = (directory / results["passed"]["attachments"][0]["source"]).read_bytes()
            self.assertNotIn(b"PRIVATE", data)
            self.assertNotIn(b"ezdtoken", data)
            self.assertEqual(json.loads(data)[0]["parameters"], ["jrwa"])

    def test_replay_never_writes(self):
        rpc = Mock()
        rpc.TestRun.filter.return_value = [{"plan": 71}]
        rpc.TestExecution.filter.return_value = [{"case": 4862, "status": 4, "id": 123}]
        run = report.RUNNER["run"]
        with self.assertRaises(ValueError):
            run(rpc, 53, True, "postman-api", replay=True)
        with patch.dict(run.__globals__, execute_remote=Mock(return_value={
            4862: ("PASS", 200, 3, 3, 1, [])
        })):
            self.assertEqual(run(rpc, 53, False, "postman-api"), 2)
            self.assertEqual(run(rpc, 53, False, "postman-api", replay=True), 0)
        rpc.TestExecution.update.assert_not_called()
        rpc.TestExecution.add_comment.assert_not_called()


if __name__ == "__main__":
    unittest.main()

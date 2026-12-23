import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import sd_allure as report


class ApiReportTests(unittest.TestCase):
    def test_generate_prints_url_returned_by_playwright(self):
        publisher = Mock()
        publisher.publish_allure_report.return_value = "https://reports.example/TR-53/batch/"

        def generate_report(command, check):
            widgets = Path(command[-1]) / "widgets"
            widgets.mkdir(parents=True)
            report.save(widgets / "summary.json", {"statistic": {"total": 1, "passed": 1}})

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            "sys.modules", kiwi_run_and_sync=publisher
        ), patch.object(report, "ROOT", Path(tmp)), patch.object(
            report.subprocess, "run", side_effect=generate_report
        ), patch("builtins.print") as output:
            results = Path(tmp) / "results" / "batch"
            results.mkdir(parents=True)
            report.save(results.with_suffix(".json"), {"passed": 1})
            report.generate(results, 53, smoke=True)
            publisher.publish_allure_report.assert_called_once_with(Path(tmp) / "TR-53" / "batch")
            output.assert_called_once_with("ALLURE_URL=https://reports.example/TR-53/batch/", flush=True)

    def test_transfer_failure_stops_stage_without_url(self):
        publisher = Mock()
        publisher.publish_allure_report.return_value = None
        with patch.dict("sys.modules", kiwi_run_and_sync=publisher), patch("builtins.print") as output:
            with self.assertRaisesRegex(ValueError, "Nie udało się opublikować"):
                report.publish_local(Path("TR-53/batch"))
            output.assert_not_called()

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

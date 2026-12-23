"""Token-only mode: no browser sessions, configuration changes or Kiwi writes."""
from datetime import timezone
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch

import sd_allure as report

worker = runpy.run_path(str(Path(__file__).with_name("run-postman.py")))
runner = report.RUNNER


class TestSmoke(unittest.TestCase):
    def test_skip_cannot_be_published_or_start_browser(self):
        rpc = Mock()
        rpc.TestRun.filter.return_value = [{"plan": 71}]
        rpc.TestExecution.filter.return_value = [{"case": 4883, "id": 20, "status": 4}]
        run = runner["run"]
        with self.assertRaises(ValueError):
            run(rpc, 53, True, "host", smoke=True)
        result = Mock(returncode=0, stderr="", stdout=json.dumps({
            "4883": {"outcome": "SKIP", "reason": "Brak faktury"}}))
        with patch.dict(run.__globals__, {k: Mock(side_effect=AssertionError(k)) for k in
                        ("execute_finance", "live_samples", "prepare_integration")}), \
                patch("subprocess.run", return_value=result) as ssh:
            self.assertNotEqual(run(rpc, 53, False, "host", smoke=True, settings={"a": 1}), 0)
            self.assertIn("--smoke", ssh.call_args.args[0][-1])
        rpc.TestExecution.update.assert_not_called()
        rpc.TestExecution.add_comment.assert_not_called()

    def test_skip_is_not_full_pass(self):
        response = Mock(returncode=0, stderr="", stdout='{"4883":{"outcome":"SKIP","reason":"test"}}')
        with patch("subprocess.run", return_value=response):
            with self.assertRaises(ValueError):
                runner["execute_remote"]("host", [4862], smoke=True)
            response.stdout = '{"4862":{"outcome":"SKIP","reason":"test"}}'
            with self.assertRaises(ValueError):
                runner["execute_remote"]("host", [4862])

    def test_contract_and_missing_form(self):
        read = worker["smoke_read"]
        get = Mock(side_effect=[[], [{"bad": 1}], [], []])
        with patch.dict(read.__globals__, {"client": lambda _: get, "ZoneInfo": lambda _: timezone.utc}):
            self.assertTrue(read(4870, {}, {}, {})["empty"])
            self.assertEqual(read(4870, {}, {}, {})["outcome"], "FAIL")
            self.assertEqual(read(4887, {}, {}, {})["outcome"], "SKIP")
            self.assertEqual(read(4889, {}, {}, {})["outcome"], "SKIP")

    def test_document_belongs_to_this_case(self):
        read = worker["smoke_read"]
        sample = dict(SD_DOCUMENT_ID="5", SD_CASE_ID="1", SD_DOCUMENT_TITLE="ABC")
        doc = dict(dokument_id=5, dokument_tytul="ABC", sprawy=[dict(sprawa_id=1)])
        with patch.dict(read.__globals__, {
                "client": lambda _: Mock(return_value=doc), "ZoneInfo": lambda _: timezone.utc}):
            self.assertEqual(read(4865, {}, sample, {})["outcome"], "PASS")
            doc["sprawy"][0]["sprawa_id"] = 2
            self.assertEqual(read(4865, {}, sample, {})["outcome"], "FAIL")

    def test_smoke_report(self):
        records = {"4884": {"outcome": "SKIP", "reason": "Brak faktury"},
                   "4873": {"outcome": "BLOCKED", "requests": [
                       {"method": "GET", "endpoint": "lista-spraw-interesanta", "http": 403}]}}
        rows = [dict(case=int(k), case__summary="test") for k in records]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "batch"
            report.write_results(directory, 53, rows, records, smoke=True)
            data = {r["status"]: r for r in (json.loads(p.read_bytes()) for p in directory.glob("*-result.json"))}
            self.assertEqual(data["skipped"]["description"], "Brak faktury")
            self.assertIn("lista-spraw-interesanta — HTTP 403", data["broken"]["description"])
            self.assertIn("SMOKE", data["broken"]["historyId"])

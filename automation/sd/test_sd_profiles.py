"""Offline checks for the profile transport. No calls to eZD or Kiwi."""
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

import sd_fixture as sd


class SDProfileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "demo.json"
        overrides = patch.multiple(sd, INSTANCE="demo", ORIGIN="https://demo.dev.ezd",
                                   DEFAULT_CONFIG=self.path, _runtime=None)
        overrides.start()
        self.addCleanup(overrides.stop)
        self.data = dict(EZD_INSTANCE="demo", SD_TOKEN_ID="ezd-api-demo-person",
                         PROFILE_SECRET="test-only", SD_ROLE="pracownik", SD_JRWA="0000", SD_STATION="st_1")

    def test_no_local_profile_required(self):
        with patch("ssl.get_default_verify_paths") as paths:
            paths.return_value.cafile = "system-ca"
            sd.configure_runtime(self.data, self.path)
        (self.path.parent / "proba-sd.pdf").write_bytes(b"%PDF-1.7")
        cfg = sd.read_config(self.path, True)
        self.assertEqual(cfg["token"], self.data["PROFILE_SECRET"])
        self.assertEqual((cfg["station"], cfg["jrwa"]), ("st_1", "0000"))
        self.assertEqual(sd.read_pdf(self.path, cfg), b"%PDF-1.7")
        self.assertFalse(self.path.exists())

    def test_no_credential_fallback(self):
        for key, value in [("EZD_INSTANCE", "other"), ("SD_TOKEN_ID", "ezd-api-other-test"),
                           ("PROFILE_SECRET", ""), ("SD_TOKEN_ID", "-"), ("SD_STATION", "")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                sd.configure_runtime(dict(self.data, **{key: value}), self.path)

    def test_missing_reference_is_blocked(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-postman.py")))
        argv = ["run-postman.py", "--config", str(self.path), "delivery-confirmation"]
        with patch("sys.argv", argv), patch("sys.stderr", new_callable=io.StringIO) as log, \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            runner["main"]()
        self.assertEqual(json.loads(out.getvalue())["4885"]["outcome"], "BLOCKED")
        self.assertIn("demo-delivery.json", log.getvalue())

    def test_preflight_checks_only_selected_cases(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        check = runner["check_samples"]
        with patch.object(sd, "read_config", return_value={"jrwa": "3125"}), patch.object(sd, "client") as client:
            self.assertEqual(check({"folders-empty"}), [])
            client.assert_not_called()
            rows = [{"symbol": "Fn.0000.1.2026", "sprawa_id": 1, "sprawa_tytul": "A"}]
            client.return_value.return_value = rows
            issues = check({"folders-filter", "delivery-confirmation", "folders-all"})
            self.assertEqual([i[0] for i in issues], [["delivery-confirmation"], ["folders-filter"]])
            for year in [2026, 2024]:
                rows.append(dict(rows[0], symbol=f"Fn.3125.1.{year}"))
            self.assertEqual(check({"folders-filter"}), [])
            rows.pop(0)
            self.assertEqual(len(check({"folders-filter"})), 1)

    def test_preflight_blocks_writes(self):
        from unittest.mock import Mock
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        rpc = Mock()
        rpc.TestRun.filter.return_value = [{"plan": 71}]
        rpc.TestExecution.filter.return_value = [{"status": 1, "case": 4871}]
        with patch("subprocess.run") as remote, patch("sys.stdout", new_callable=io.StringIO):
            remote.return_value.returncode = 0
            remote.return_value.stdout = json.dumps([[["folders-filter"], "Brak danych"]])
            with self.assertRaisesRegex(ValueError, "Braki danych"):
                runner["run"](rpc, 53, True, "postman-api", settings=self.data)
            self.assertEqual(remote.call_count, 1)
            self.assertNotIn(self.data["PROFILE_SECRET"], str(remote.call_args.args))
        rpc.TestExecution.update.assert_not_called()
        rpc.TestExecution.add_comment.assert_not_called()

    def test_report_stage_without_secret(self):
        pipeline = Path(__file__).with_name("Jenkinsfile").read_text(encoding="utf-8")
        code = pipeline.split("python3 - <<'PY' | ssh", 1)[1].split("\n", 1)[1].split("\nPY\n")[0]
        env = self.data.copy()
        del env["PROFILE_SECRET"]
        with patch.dict("os.environ", env, clear=True), patch("sys.stdout", new_callable=io.StringIO) as out:
            exec(code, {})
        self.assertEqual(json.loads(out.getvalue()), dict(env, PROFILE_SECRET=""))

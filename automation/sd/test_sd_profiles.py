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

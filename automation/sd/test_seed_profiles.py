import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import seed_profiles as profiles


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.raw = dict(PROFILE_NAME="demo", EZD_INSTANCE="demo.dev.ezd", STATION="st_1",
                        STANDARD_ROLE="pracownik", JRWA="0000", TOKEN_ID="ezd-api-demo-user",
                        TOKEN="example-secret")
        self.preview = [dict(station="st_1"), dict(instance="https://demo.dev.ezd", apply=False),
                        dict(jrwa="0000"), dict(result="PREVIEW")]

    def test_preview_only(self):
        with patch.object(profiles.seed_job, "postman", return_value=self.preview) as post, \
                patch.object(profiles.seed_job, "browser") as browser:
            row = profiles.validate(self.raw)
        payload = post.call_args.args[0]
        self.assertEqual(payload["APPLY"], "false")
        self.assertEqual(payload["TOKEN"], self.raw["TOKEN"])
        browser.assert_called_once_with("demo", "st_1", "pracownik", [], check_jrwa="0000")
        self.assertNotIn("TOKEN", row)

    def test_auto_station_and_name(self):
        with patch.object(profiles.seed_job, "postman", return_value=self.preview) as post, \
                patch.object(profiles.seed_job, "browser", return_value="st_1") as browser:
            row = profiles.validate(dict(self.raw, STATION="", PROFILE_NAME=""))
        self.assertEqual(row["PROFILE_NAME"], "demo-pracownik")
        self.assertEqual(post.call_args.args[0]["STATION"], "st_1")
        browser.assert_called_once_with("demo", "", "pracownik", [], check_jrwa="0000")

    def test_invalid_inputs(self):
        for key, value in (("EZD_INSTANCE", "example.org"), ("PROFILE_NAME", "../outside"),
                           ("TOKEN_ID", "ezd-api-other-user"), ("TOKEN", ""),
                           ("STANDARD_ROLE", "bad;role"), ("JRWA", "00,01"), ("STATION", "bad/id")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                profiles.validate(dict(self.raw, **{key: value}))

    def test_mismatch_stops_before_browser(self):
        for index, field in enumerate(("station", "instance", "jrwa", "result")):
            rows = [r.copy() for r in self.preview]
            rows[index][field] = "wrong"
            with patch.object(profiles.seed_job, "postman", return_value=rows), \
                    patch.object(profiles.seed_job, "browser") as browser, self.assertRaises(ValueError):
                profiles.validate(self.raw)
            browser.assert_not_called()

    def test_save_safe_fields_and_explicit_replacement(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(profiles, "DIRECTORY", Path(tmp)):
            profiles.save(self.raw, False)
            path = Path(tmp) / "demo.json"
            self.assertNotIn(self.raw["TOKEN"], path.read_text())
            new = dict(self.raw, JRWA="3125", TOKEN_ID="", TOKEN="")
            with self.assertRaises(ValueError):
                profiles.save(new, False)
            self.assertEqual(json.loads(path.read_text())["JRWA"], "0000")
            profiles.save(new, True)
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                profiles.catalogue()
            self.assertEqual(out.getvalue().strip(), "demo | demo | st_1 | 3125;demo;st_1;3125;pracownik;-")

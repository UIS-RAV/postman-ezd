import base64
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import seed_data as seed


class SeedTests(unittest.TestCase):
    def schedule(self, cases=4, incoming=5, outgoing=2, years="2024,2025", classes="001,3125"):
        return seed.plan(cases, incoming, outgoing, years, classes, "pismo,wniosek", datetime(2026, 1, 1))

    def test_exact_totals_and_distribution(self):
        rows = self.schedule()
        self.assertEqual(len({(d.year, code) for d, code, _ in rows}), 4)
        self.assertEqual([len(items) for _, _, items in rows], [2, 2, 2, 1])
        directions = [direction for _, _, items in rows for direction, kind in items]
        self.assertEqual(directions.count("DKP"), 5)
        self.assertEqual(directions.count("OUT"), 2)
        self.assertEqual(self.schedule(incoming=0, outgoing=0)[0][2], [])

    def test_invalid_plan(self):
        for changes in (dict(cases=0), dict(cases=1), dict(years="2027"), dict(classes="12,12"),
                        dict(incoming=-1), dict(outgoing=5000), dict(classes="12;34")):
            with self.subTest(changes), self.assertRaises(ValueError):
                self.schedule(**changes)

    def test_custom_identity_without_profile(self):
        settings = {"TOKEN": "opaque", "STATION": "stan_1", "JRWA": "001,3125"}
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "missing"
            config = seed.configuration(settings, profile, None)
            self.assertEqual(config["station"], "stan_1")
            with self.assertRaises(ValueError):
                seed.configuration(dict(settings, STATION=""), profile, None)

    @patch("seed_data.emit")
    @patch("sd_fixture.writer")
    @patch("sd_fixture.client")
    def test_preview_no_writes(self, client, writer, emit):
        seed.populate({}, self.schedule(), "abc", False, True)
        writer.return_value.assert_not_called()
        self.assertEqual(emit.call_args.kwargs["result"], "PREVIEW")

    def test_pdf_readback(self):
        post = Mock(return_value={"dokument_id": 1, "file_id": 12})
        get = Mock(return_value={"file_id": 12, "file_mime": "application/pdf", "file_name": "test-1.pdf",
                                 "file_content": base64.b64encode(seed.make_pdf("1")).decode()})
        self.assertEqual(seed.add_pdf(post, get, "1"), "12")
        get.return_value["file_content"] = "changed"
        with self.assertRaises(ValueError):
            seed.add_pdf(post, get, "1")


if __name__ == "__main__":
    unittest.main()

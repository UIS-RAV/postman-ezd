import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deploy_playwright as deploy


class PlaywrightDeployTests(unittest.TestCase):
    def setUp(self):
        node = patch.object(deploy.subprocess, "run")
        self.addCleanup(node.stop)
        self.node = node.start()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {name: b"x = 1\n" for name in deploy.FILES}
        self.apply("first")
        self.assertEqual(self.node.call_count, 4)
        self.files.update({"run-kiwi.py": b"x = 2\n", "sd_allure.py": b"x = 3\n"})

    def apply(self, revision="second", check=False):
        with tempfile.TemporaryDirectory(dir=self.root) as stage:
            deploy.install(self.root, Path(stage), revision, self.files, check)

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.root.iterdir()}

    def test_preview_update_and_repeat(self):
        (self.root / "fixture.json").write_bytes(b"keep")
        before = self.snapshot()
        self.apply(check=True)
        self.assertEqual(before, self.snapshot())
        self.apply()
        after = self.snapshot()
        self.assertEqual({name for name in before if before[name] != after[name]},
                         {"run-kiwi.py", "sd_allure.py", deploy.STATE})
        self.assertEqual(after["sd_allure.py"][1], self.files["sd_allure.py"])
        self.apply()
        self.assertEqual(after, self.snapshot())

    def test_local_edit(self):
        (self.root / "sd_allure.py").write_bytes(b"local")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Lokalna"):
            self.apply()
        self.assertEqual(before, self.snapshot())

    def test_bad_syntax(self):
        before = self.snapshot()
        self.files["sd_allure.py"] = b"def ("
        with self.assertRaises(SyntaxError):
            self.apply()
        self.assertEqual(before, self.snapshot())

    def test_rollback_on_second_file(self):
        before = self.snapshot()
        replace = os.replace

        def fail_second(src, dest):
            if dest.name == "sd_allure.py":
                raise OSError("test")
            replace(src, dest)

        with patch.object(os, "replace", side_effect=fail_second), self.assertRaises(OSError):
            self.apply()
        self.assertEqual(before, self.snapshot())

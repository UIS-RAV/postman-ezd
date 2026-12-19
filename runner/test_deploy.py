"""Linux tests for the Postman API installer. No network or real releases."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import deploy


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.releases = self.root / "api-tests/releases"
        self.current = self.releases.parent / "current"
        self.files = {"package.json": b'{"name":"ezd-sd-tests"}',
                      "package-lock.json": b"{}", "check-assertions.cjs": b""}
        self.commands = []

        def simulate(cmd, cwd, **kwargs):
            self.commands.append(cmd[1])
            if cmd[1] == "ci":
                (cwd / "node_modules/newman").mkdir(parents=True)
            return subprocess.CompletedProcess(cmd, 0)

        mock = patch.object(deploy.subprocess, "run", side_effect=simulate)
        self.run_cmd = mock.start()
        self.addCleanup(mock.stop)
        self.install("a")
        self.commands.clear()

    def install(self, name, apply=True):
        deploy.install_api(self.root, name * 40, self.files, apply)

    def test_reuse_and_rotation(self):
        self.files["README.md"] = b"changed"
        self.install("b")
        self.assertEqual(self.commands, ["ls", "check-assertions.cjs"])
        self.install("c")
        self.assertEqual({p.name for p in self.releases.iterdir()}, {"b"*40, "c"*40})
        self.assertTrue((self.current / "node_modules/newman").is_dir())

    def test_lock_or_manifest_change(self):
        for name, key in [("b", "package.json"), ("c", "package-lock.json")]:
            self.files[key] += b" "
            self.commands.clear()
            self.install(name)
            self.assertEqual(self.commands, ["ci", "check-assertions.cjs"])

    def test_missing_modules(self):
        (self.current / "node_modules/newman").rmdir()
        self.install("b")
        self.assertIn("ci", self.commands)

    def test_failed_checks_leave_both_releases(self):
        self.install("b")
        self.run_cmd.side_effect = [subprocess.CompletedProcess([], 0), subprocess.CalledProcessError(1, ["node"])]
        with self.assertRaises(subprocess.CalledProcessError):
            self.install("c")
        self.assertEqual(self.current.resolve().name, "b"*40)
        self.assertEqual({p.name for p in self.releases.iterdir()}, {"a"*40, "b"*40})

    def test_existing_install_preview_and_unrelated_paths(self):
        self.install("b")
        older = self.releases / ("c"*40)
        older.mkdir()
        for name, content in self.files.items():
            (older / name).write_bytes(content)
        deploy.os.utime(older, (1, 1))
        ignored = [self.releases / "notes", self.releases / ("d"*40), self.releases / ("e"*40)]
        ignored[0].mkdir()
        ignored[1].mkdir()
        ignored[2].symlink_to(self.root)
        self.commands.clear()
        self.install("b", False)
        self.assertTrue(older.exists())
        self.install("b")
        self.assertFalse(older.exists())
        self.assertTrue(all(path.exists() for path in ignored))
        self.assertEqual(self.commands, [])


if __name__ == "__main__":
    unittest.main()

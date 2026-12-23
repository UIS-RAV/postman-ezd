import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class JenkinsInstances(unittest.TestCase):
    def test_sd_run_flags(self):
        script = Path(__file__).with_name('Jenkinsfile').read_text(encoding='utf-8')
        flags = script[script.index('flags=""'):script.index("python3 - <<'PY' | ssh", script.index('flags=""'))]
        bash = shutil.which('bash')
        if os.name == 'nt':
            git_bash = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Git/bin/bash.exe'
            if git_bash.is_file():
                bash = str(git_bash)
        if not bash:
            self.skipTest('Bash required to run the Jenkins shell fragment')
        for check, replay, write, expected in [
            (True, False, False, '--check-only --replay'),
            (True, True, False, '--check-only --replay'),
            (False, False, False, ''),
            (False, True, False, '--replay'),
            (False, False, True, '--write'),
        ]:
            with self.subTest(check=check, replay=replay, write=write):
                env = dict(os.environ, CHECK_ONLY=str(check).lower(), REPLAY_ALL=str(replay).lower(),
                           WRITE_KIWI=str(write).lower(), SD_MODE="FULL")
                actual = subprocess.check_output([bash, '-eu', '-c', flags + 'printf %s "$flags"'],
                                                 env=env, text=True)
                self.assertEqual(actual, expected)
                env["SD_MODE"] = "SMOKE"
                smoke = subprocess.run([bash, '-eu', '-c', flags + 'printf %s "$flags"'],
                                       env=env, text=True, capture_output=True)
                if write:
                    self.assertNotEqual(smoke.returncode, 0)
                else:
                    self.assertEqual(smoke.returncode, 0)
                    self.assertEqual(smoke.stdout, ("--smoke " + expected).strip())

    def setUp(self):
        files = ['Jenkinsfile', 'Jenkinsfile.profile', 'Jenkinsfile.seed', 'Jenkinsfile.standard']
        readers = [Path(__file__).with_name(f).read_text(encoding='utf-8').split(
            'def aliases = instances.keySet().toList()')[0] for f in files]
        self.assertEqual(len(set(readers)), 1)
        self.reader = readers[0].split("<<'PY'")[1].split('\nPY\n')[0]

    def run_catalogue(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ezd-instances.json'
            path.write_text(raw, encoding='utf-8')
            code = self.reader.replace("'/opt/jenkins-test-automation/current/config/ezd-instances.json'", repr(str(path)))
            return subprocess.run([sys.executable, '-c', code], text=True, capture_output=True)

    def test_alias_is_not_hostname(self):
        result = self.run_catalogue(json.dumps({'olcom2-dev': 'https://olcom2.dev.ezd',
                                               'rc-reo': 'https://reorganizacja.dev.ezd/'}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ['olcom2-dev;olcom2', 'rc-reo;reorganizacja'])

    def test_invalid_catalogue_stops_job(self):
        for raw in ['{}', '[]', '{"a":"https://a.dev.ezd","a":"https://b.dev.ezd"}',
                    '{"bad;alias":"https://a.dev.ezd"}', '{"a":"https://a.dev.ezd.example.org"}',
                    '{"a":"http://a.dev.ezd"}', '{"a":"https://a.dev.ezd/path"}']:
            with self.subTest(raw=raw):
                self.assertNotEqual(self.run_catalogue(raw).returncode, 0)

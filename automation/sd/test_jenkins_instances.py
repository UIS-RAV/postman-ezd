import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class JenkinsInstances(unittest.TestCase):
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

"""Prevent malformed generated scripts from reaching a real camera."""
import importlib.util
from pathlib import Path
import subprocess
import unittest

spec = importlib.util.spec_from_file_location('nano_loopback_runner',
    Path(__file__).resolve().parents[1] / 'scripts/nano_loopback_probe.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class NanoPayloadTests(unittest.TestCase):
    @staticmethod
    def payload(report):
        return ("env -u PYTHONHOME python3 - <<'USB'\nprint('preflight')\nUSB\n"
                "env -u PYTHONHOME python3 - <<'REPORT'\n" + report + "\nREPORT\n"
                "env -u PYTHONHOME python3 - <<'USB'\nprint('postflight')\nUSB\n")

    def test_valid_generated_shell_and_python(self):
        runner.validate_payload(self.payload("print('result\\n')"))

    def test_report_newline_escape_fails_before_device_access(self):
        # This was valid shell but invalid embedded Python in the real first run.
        with self.assertRaises(SyntaxError):
            runner.validate_payload(self.payload("print('result\n')"))

    def test_shell_syntax_fails_before_device_access(self):
        with self.assertRaises(subprocess.CalledProcessError):
            runner.validate_payload('if ; then\n' + self.payload("print('result')"))

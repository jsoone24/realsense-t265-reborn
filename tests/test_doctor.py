"""Hardware-free preflight tests. No real camera, GPU or WSL required."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("doctor", ROOT / "scripts/doctor.py")
assert SPEC is not None and SPEC.loader is not None
doctor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(doctor)


class DoctorTests(unittest.TestCase):
    def test_wsl_detection(self):
        self.assertTrue(doctor.is_wsl("6.6-microsoft-standard-WSL2", {}))
        self.assertTrue(doctor.is_wsl("linux", {"WSL_DISTRO_NAME": "Ubuntu"}))
        self.assertFalse(doctor.is_wsl("6.8-generic", {}))

    def test_os_release_allowlist(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "os-release"
            path.write_text('ID=ubuntu\nVERSION_ID="24.04"\nSECRET=nope\nBROKEN\n')
            self.assertEqual(doctor.os_release(path), {"ID": "ubuntu", "VERSION_ID": "24.04"})

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(doctor.read_text(Path(folder) / "missing"), "")

    def test_missing_tool(self):
        with patch.object(doctor.shutil, "which", return_value=None):
            self.assertEqual(doctor.probe(["cmake", "--version"]), {"status": "MISSING"})

    def test_timeout(self):
        with patch.object(doctor.shutil, "which", return_value="/usr/bin/cmake"), patch.object(
            doctor.subprocess, "run", side_effect=subprocess.TimeoutExpired("cmake", 5)
        ):
            self.assertEqual(doctor.probe(["cmake", "--version"]), {"status": "TIMEOUT"})

    def test_command_error(self):
        result = subprocess.CompletedProcess(["pkg-config"], 1, "", "missing package")
        with patch.object(doctor.shutil, "which", return_value="/usr/bin/pkg-config"), patch.object(
            doctor.subprocess, "run", return_value=result
        ):
            self.assertEqual(doctor.probe(["pkg-config", "--version"])["status"], "ERROR")

    def test_usb_is_candidate_only_and_omits_serial(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            device = root / "1-1"
            device.mkdir()
            for name, value in {"product": "Intel RealSense T265", "manufacturer": "Intel",
                                "serial": "PRIVATE-SERIAL", "speed": "5000"}.items():
                (device / name).write_text(value)
            other = root / "1-2"
            other.mkdir()
            (other / "product").write_text("Unrelated Webcam")
            result = doctor.usb_candidates(root)
            self.assertEqual(result["status"], "CANDIDATES")
            self.assertEqual(len(result["candidates"]), 1)
            self.assertNotIn("PRIVATE-SERIAL", json.dumps(result))
            self.assertNotIn("Unrelated Webcam", json.dumps(result))

    def test_no_usb_match_is_not_a_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(doctor.usb_candidates(Path(folder))["status"], "NO_NAME_MATCH")
            self.assertEqual(doctor.usb_candidates(Path(folder) / "missing")["status"], "UNAVAILABLE")

    def test_goal_and_core_files(self):
        goal = (ROOT / "GOAL.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(0 < len(goal) <= 4000)
        for name in ("AGENTS.md", "SPEC.md", "PLAN.md", "STATUS.md", "START_HERE.md"):
            self.assertTrue((ROOT / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()

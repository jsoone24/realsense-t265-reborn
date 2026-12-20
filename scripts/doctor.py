#!/usr/bin/env python3
"""Read-only preflight. Never opens the camera or installs/configures software."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    allowed = {"ID", "VERSION_ID", "PRETTY_NAME"}
    result = {}
    for line in read_text(path).splitlines():
        key, sep, value = line.partition("=")
        if sep and key in allowed:
            result[key] = value.strip().strip('"').strip("'")
    return result


def is_wsl(kernel: str, env: dict[str, str]) -> bool:
    return "microsoft" in kernel.lower() or bool(env.get("WSL_INTEROP") or env.get("WSL_DISTRO_NAME"))


def probe(argv: list[str], timeout: float = 5.0) -> dict[str, Any]:
    """Only call with fixed, non-mutating commands; never accept shell strings."""
    executable = shutil.which(argv[0])
    if not executable:
        return {"status": "MISSING"}
    try:
        result = subprocess.run(
            [executable, *argv[1:]], capture_output=True, text=True,
            errors="replace", timeout=timeout, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT"}
    except OSError as exc:
        return {"status": "ERROR", "error_type": type(exc).__name__}
    output = (result.stdout + "\n" + result.stderr).strip()
    home = str(Path.home())
    if home and home != "/":
        output = output.replace(home, "~")
    return {"status": "OK" if result.returncode == 0 else "ERROR",
            "returncode": result.returncode, "output": output[:1200]}


def usb_candidates(root: Path = Path("/sys/bus/usb/devices")) -> dict[str, Any]:
    """Name-based hints only; boot identities vary. Do not read serial files."""
    if not root.is_dir():
        return {"status": "UNAVAILABLE", "candidates": []}
    candidates = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return {"status": "UNAVAILABLE", "candidates": []}
    for entry in entries:
        product = read_text(entry / "product")
        maker = read_text(entry / "manufacturer")
        description = f"{maker} {product}".lower()
        if not any(word in description for word in ("t265", "tracking", "movidius")):
            continue
        candidates.append({
            "product": product[:100], "manufacturer": maker[:100],
            "vendor_id": read_text(entry / "idVendor")[:8],
            "product_id": read_text(entry / "idProduct")[:8],
            "sysfs_speed_mbps": read_text(entry / "speed")[:16],
        })
    return {"status": "CANDIDATES" if candidates else "NO_NAME_MATCH",
            "candidates": candidates,
            "note": "Not SDK detection, permission, bandwidth or streaming validation. No name match is inconclusive."}


def collect() -> dict[str, Any]:
    kernel = platform.release()
    versions = {
        "git": ["git", "--version"], "cmake": ["cmake", "--version"],
        "ninja": ["ninja", "--version"], "cxx": ["c++", "--version"],
        "pkg_config": ["pkg-config", "--version"],
        "libusb": ["pkg-config", "--modversion", "libusb-1.0"],
        "glfw": ["pkg-config", "--modversion", "glfw3"],
        "installed_librealsense": ["pkg-config", "--modversion", "realsense2"],
    }
    return {
        "schema_version": 1,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Environment hints only; no device open, SDK initialization, network, install or configuration changes.",
        "host": {"system": platform.system(), "architecture": platform.machine(),
                 "kernel": kernel, "os_release": os_release(),
                 "is_wsl": is_wsl(kernel, os.environ), "python": platform.python_version()},
        "gui_hints": {"display_set": bool(os.environ.get("DISPLAY")),
                      "wayland_display_set": bool(os.environ.get("WAYLAND_DISPLAY")),
                      "wslg_mount_present": Path("/mnt/wslg").exists()},
        "tools": {name: probe(command) for name, command in versions.items()},
        "sdk_executables_present": {name: bool(shutil.which(name)) for name in
                                    ("realsense-viewer", "rs-enumerate-devices")},
        "gpu": probe(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                      "--format=csv,noheader,nounits"]),
        "usb": usb_candidates(),
        "hardware_validation": "NOT_TESTED",
        "next_action": "Review WSL/USB/dependencies, then follow docs/bootstrap.md. Request approval before system changes.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the full diagnostic report as JSON.")
    args = parser.parse_args()
    report = collect()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("T265 Reborn preflight — hardware NOT_TESTED")
        print(json.dumps(report["host"], ensure_ascii=False))
        for name, info in report["tools"].items():
            print(f"{name}: {info['status']}")
        print(f"GPU query: {report['gpu']['status']}")
        print(f"USB name scan: {report['usb']['status']}")
        print("Use --json for detail. Exit 0 means report generation, not camera support.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

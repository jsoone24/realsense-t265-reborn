#!/usr/bin/env python3
"""Fetch pinned artifacts and extract them locally. Never installs OS packages."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local_path(value: str) -> Path:
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT / ".deps"):
        raise ValueError(f"Dependency path must remain in .deps: {value}")
    return path


def fetch(item: dict, offline: bool) -> Path:
    path = local_path(item["path"])
    if path.exists():
        if digest(path) != item["sha256"]:
            raise ValueError(f"Existing artifact hash mismatch: {path}")
        return path
    if offline:
        raise FileNotFoundError(path)
    if not item["url"].startswith("https://"):
        raise ValueError("HTTPS required")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    size = 0
    try:
        with urllib.request.urlopen(item["url"], timeout=60) as response:
            with temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > item["bytes"]:
                        raise ValueError("Download exceeds pinned size")
                    output.write(chunk)
        if size != item["bytes"] or digest(temporary) != item["sha256"]:
            raise ValueError(f"Artifact size/hash mismatch: {item['name']}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Only verify cached artifacts")
    parser.add_argument("--manifest", type=Path, default=ROOT / "dependencies.lock.json")
    parser.add_argument("--extract", action="store_true", help="Extract absent sources and local .deb contents")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    dependencies = manifest["dependencies"]
    required = sum(d["bytes"] for d in dependencies)
    if shutil.disk_usage(ROOT).free < required * 4:
        raise RuntimeError("Insufficient space for downloads and extracted sources")
    for item in dependencies:
        path = fetch(item, args.offline)
        if args.extract and item["kind"] == "tar":
            destination = local_path(item["extract_to"])
            source = destination / item["name"]
            if not source.exists():
                destination.mkdir(parents=True, exist_ok=True)
                with tarfile.open(path) as archive:
                    archive.extractall(destination, filter="data")
        elif args.extract and item["kind"] == "deb":
            subprocess.run(["dpkg-deb", "-x", str(path), str(local_path(item["extract_to"]))],
                           check=True, timeout=60)
        elif args.extract and item["kind"] in ("wheel", "zip"):
            destination=local_path(item["extract_to"])
            with zipfile.ZipFile(path) as archive:
                if sum(x.file_size for x in archive.infolist())>500*1024*1024:
                    raise ValueError("ZIP expansion exceeds local budget")
                if any('\\' in x.filename or ':' in x.filename for x in archive.infolist()):
                    raise ValueError("Invalid ZIP member path")
                if any(not (destination/x.filename).resolve().is_relative_to(destination) for x in archive.infolist()):
                    raise ValueError("Invalid ZIP member path")
                archive.extractall(destination)
        print(f"SHA256 PASS {item['name']}")


if __name__ == "__main__":
    main()

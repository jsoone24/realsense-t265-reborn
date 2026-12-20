#!/usr/bin/python3
"""Resolve a project-local ROS2 Jazzy visualization runtime (RViz2 + extra msgs).

Read-only with respect to the host: it queries dpkg state with ``dpkg-query`` and
never installs anything. Two subcommands:

  metadata  Download signed repository indices over HTTPS into .deps/ros-viz/meta,
            verify InRelease signatures with gpgv and the Packages SHA256 listed in
            InRelease.
  resolve   Compute the Depends/Pre-Depends closure of the root packages from the
            verified indices, skipping packages satisfied by the host dpkg database
            or by the existing pinned .deps/ros layer, and write a lock manifest in
            the schema used by scripts/fetch_dependencies.py.

Requires the system python3 with apt_pkg (python3-apt) for Debian version semantics.
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

import apt_pkg

ROOT = Path(__file__).resolve().parents[1]
ROS_KEY_FPR = "C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654"
UBUNTU_KEYRING = Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg")
ROS_BASE = "https://repo.ros2.org/ubuntu/main/"
UBUNTU_BASE = "https://archive.ubuntu.com/ubuntu/"
DEFAULT_ROOTS = [
    "ros-jazzy-tf2-msgs",
    "ros-jazzy-nav-msgs",
    "ros-jazzy-visualization-msgs",
    "ros-jazzy-rviz2",
    "ros-jazzy-rviz-default-plugins",
]
# (label, base url, suite, components, compressed index name, keyring)
REPOS = [
    ("ros", ROS_BASE, "noble", ["main"], "Packages.gz", "ros"),
    ("ubuntu-noble", UBUNTU_BASE, "noble", ["main", "universe"], "Packages.xz", "ubuntu"),
    ("ubuntu-noble-updates", UBUNTU_BASE, "noble-updates", ["main", "universe"], "Packages.xz", "ubuntu"),
    ("ubuntu-noble-security", UBUNTU_BASE, "noble-security", ["main", "universe"], "Packages.xz", "ubuntu"),
]
BUDGET_BYTES = 600 * 1024 * 1024
DEP_FIELDS = ("Pre-Depends", "Depends")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(url: str, path: Path, limit: int = 64 * 1024 * 1024) -> int:
    if not url.startswith("https://"):
        raise ValueError("HTTPS required")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    size = 0
    try:
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ValueError(f"Download exceeds limit: {url}")
                out.write(chunk)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return size


def inrelease_sha256(inrelease: Path) -> dict[str, tuple[str, int]]:
    entries: dict[str, tuple[str, int]] = {}
    section = False
    for line in inrelease.read_text().splitlines():
        if line.startswith("SHA256:"):
            section = True
            continue
        if section:
            if not line.startswith(" "):
                section = False
                continue
            digest, size, name = line.split()
            entries[name] = (digest, int(size))
    return entries


def gpgv(keyring: Path, inrelease: Path, expected_fpr: str | None) -> str:
    result = subprocess.run(["gpgv", "--status-fd", "1", "--keyring", str(keyring), str(inrelease)],
                            capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"gpgv failed for {inrelease}: {result.stderr}")
    valid = [l.split()[2] for l in result.stdout.splitlines() if l.startswith("[GNUPG:] VALIDSIG")]
    if not valid:
        raise RuntimeError(f"No VALIDSIG for {inrelease}")
    if expected_fpr and expected_fpr not in valid:
        raise RuntimeError(f"Unexpected signer {valid} for {inrelease}")
    return valid[0]


def meta_dir(deps: Path) -> Path:
    return deps / "ros-viz" / "meta"


def cmd_metadata(args: argparse.Namespace) -> None:
    deps = args.deps_root
    meta = meta_dir(deps)
    meta.mkdir(parents=True, exist_ok=True)
    ros_keyring = deps / "ros-viz" / "ros-keyring.gpg"
    if not ros_keyring.exists():
        shutil.copyfile(deps / "ros" / "ros-keyring.gpg", ros_keyring)
    record = {"accessed": datetime.date.today().isoformat(), "repos": [], "bytes": 0}
    for label, base, suite, components, index, keyname in REPOS:
        inrelease = meta / f"{label}.InRelease"
        record["bytes"] += download(f"{base}dists/{suite}/InRelease", inrelease)
        keyring = ros_keyring if keyname == "ros" else UBUNTU_KEYRING
        signer = gpgv(keyring, inrelease, ROS_KEY_FPR if keyname == "ros" else None)
        listed = inrelease_sha256(inrelease)
        repo = {"label": label, "base": base, "suite": suite, "signer": signer,
                "inrelease_sha256": sha256(inrelease), "indices": []}
        for component in components:
            rel = f"{component}/binary-amd64/{index}"
            expected, size = listed[rel]
            target = meta / f"{label}.{component}.{index}"
            record["bytes"] += download(f"{base}dists/{suite}/{rel}", target)
            if sha256(target) != expected or target.stat().st_size != size:
                raise RuntimeError(f"Index hash mismatch: {label} {rel}")
            repo["indices"].append({"path": rel, "sha256": expected, "bytes": size})
            print(f"VERIFIED {label} {rel} signer={signer}")
        record["repos"].append(repo)
    (meta / "metadata.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"metadata bytes {record['bytes']}")


def read_index(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix == ".gz":
        return gzip.decompress(raw).decode()
    if path.suffix == ".xz":
        return lzma.decompress(raw).decode()
    return raw.decode()


def parse_stanzas(text: str):
    for block in text.split("\n\n"):
        fields: dict[str, str] = {}
        key = None
        for line in block.splitlines():
            if line.startswith((" ", "\t")) and key:
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
        if "Package" in fields:
            yield fields


class Universe:
    def __init__(self) -> None:
        self.packages: dict[str, list[dict]] = {}
        self.providers: dict[str, list[dict]] = {}

    def add(self, stanza: dict, label: str, base: str) -> None:
        if stanza.get("Architecture") not in ("amd64", "all"):
            return
        stanza["_repo"], stanza["_base"] = label, base
        self.packages.setdefault(stanza["Package"], []).append(stanza)
        for group in apt_pkg.parse_depends(stanza.get("Provides", "")):
            for name, version, _ in group:
                self.providers.setdefault(name, []).append(stanza)

    def candidates(self, name: str, version: str, op: str) -> list[dict]:
        found = [s for s in self.packages.get(name, []) if not version or
                 apt_pkg.check_dep(s["Version"], op, version)]
        return sorted(found, key=_VersionKey, reverse=True)


class _VersionKey:
    def __init__(self, stanza: dict) -> None:
        self.version = stanza["Version"]

    def __lt__(self, other: "_VersionKey") -> bool:
        return apt_pkg.version_compare(self.version, other.version) < 0


def host_state() -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
    out = subprocess.run(["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${db:Status-Abbrev}\t${Provides}\n"],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    installed: dict[str, str] = {}
    provides: dict[str, list[tuple[str, str]]] = {}
    for line in out.splitlines():
        name, version, status, prov = (line.split("\t") + ["", "", "", ""])[:4]
        if not status.startswith("ii"):
            continue
        installed[name] = version
        for group in apt_pkg.parse_depends(prov):
            for pname, pversion, _ in group:
                provides.setdefault(pname, []).append((name, pversion))
    return installed, provides


def cmd_resolve(args: argparse.Namespace) -> None:
    apt_pkg.init_system()
    deps = args.deps_root
    meta = meta_dir(deps)
    record = json.loads((meta / "metadata.json").read_text())
    universe = Universe()
    for label, base, suite, components, index, _ in REPOS:
        for component in components:
            for stanza in parse_stanzas(read_index(meta / f"{label}.{component}.{index}")):
                universe.add(stanza, label, base)
    installed, host_provides = host_state()
    existing = {d["name"]: d["version"] for d in json.loads(args.existing_lock.read_text())["dependencies"]}

    chosen: dict[str, dict] = {}
    host_used: dict[str, str] = {}
    existing_used: dict[str, str] = {}
    unresolved: list[str] = []
    reasons: dict[str, str] = {}

    def satisfied(name: str, version: str, op: str) -> bool:
        if name in chosen and (not version or apt_pkg.check_dep(chosen[name]["Version"], op, version)):
            return True
        if name in existing and (not version or apt_pkg.check_dep(existing[name], op, version)):
            existing_used[name] = existing[name]
            return True
        if name in installed and (not version or apt_pkg.check_dep(installed[name], op, version)):
            host_used[name] = installed[name]
            return True
        if not version:
            for pkg, _ in host_provides.get(name, []):
                host_used[pkg] = installed[pkg]
                return True
            for provider in chosen.values():
                if any(n == name for g in apt_pkg.parse_depends(provider.get("Provides", "")) for n, _, _ in g):
                    return True
        return False

    queue: list[tuple[str, str]] = [(root, "root") for root in args.roots]
    for root, _ in queue:
        if root in existing or root in installed:
            raise RuntimeError(f"Root already provided: {root}")
    pending = list(queue)
    while pending:
        group_text, parent = pending.pop(0)
        group = apt_pkg.parse_depends(group_text)[0] if parent != "root" else [(group_text, "", "")]
        if any(satisfied(n, v, o) for n, v, o in group):
            continue
        pick = None
        for name, version, op in group:
            real = universe.candidates(name, version, op)
            if real:
                pick = real[0]
                break
            if not version and universe.providers.get(name):
                pick = sorted(universe.providers[name], key=_VersionKey, reverse=True)[0]
                break
        if pick is None:
            unresolved.append(f"{group_text} (needed by {parent})")
            continue
        chosen[pick["Package"]] = pick
        reasons[pick["Package"]] = parent
        for field in DEP_FIELDS:
            for dep in pick.get(field, "").split(","):
                if dep.strip():
                    pending.append((dep.strip(), pick["Package"]))

    total = sum(int(s["Size"]) for s in chosen.values())
    print(f"chosen {len(chosen)} packages, download {total} bytes; host-satisfied {len(host_used)}; "
          f"existing-layer {len(existing_used)}; unresolved {len(unresolved)}")
    for item in unresolved:
        print("UNRESOLVED", item)
    if unresolved:
        sys.exit(2)
    if total > BUDGET_BYTES:
        for s in sorted(chosen.values(), key=lambda s: -int(s["Size"]))[:40]:
            print(s["Size"], s["Package"], "<-", reasons[s["Package"]])
        raise SystemExit(f"Closure {total} bytes exceeds budget {BUDGET_BYTES}")

    dependencies = []
    for name in sorted(chosen):
        s = chosen[name]
        filename = s["Filename"]
        dependencies.append({
            "name": name, "version": s["Version"], "kind": "deb",
            "url": s["_base"] + filename,
            "path": ".deps/ros-viz/downloads/" + Path(filename).name,
            "bytes": int(s["Size"]), "sha256": s["SHA256"],
            "extract_to": ".deps/ros-viz/prefix", "repo": s["_repo"], "required_by": reasons[name],
        })
    lock = {
        "schema": 1,
        "scope": "local extracted Jazzy RViz2 + extra msgs layer over .deps/ros, no dpkg install",
        "accessed": record["accessed"],
        "roots": args.roots,
        "verified": "InRelease via gpgv (ROS signer %s, Ubuntu archive keyring); index SHA256 from InRelease; "
                    "per-deb SHA256/size from verified Packages" % ROS_KEY_FPR,
        "repositories": record["repos"],
        "layered_over": "dependencies-ros.lock.json (.deps/ros/prefix)",
        "existing_layer_packages_used": dict(sorted(existing_used.items())),
        "existing_layer_version_drift": {n: {"pinned": v, "index": universe.candidates(n, "", "")[0]["Version"]}
                                         for n, v in sorted(existing_used.items())
                                         if universe.candidates(n, "", "") and
                                         universe.candidates(n, "", "")[0]["Version"] != v},
        "host_assumed_packages": dict(sorted(host_used.items())),
        "total_bytes": total,
        "dependencies": dependencies,
    }
    args.output.write_text(json.dumps(lock, indent=2) + "\n")
    print(f"wrote {args.output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--deps-root", type=Path, default=ROOT / ".deps")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("metadata")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("--roots", nargs="+", default=DEFAULT_ROOTS)
    resolve.add_argument("--existing-lock", type=Path, default=ROOT / "dependencies-ros.lock.json")
    resolve.add_argument("--output", type=Path, default=ROOT / "dependencies-ros-viz.lock.json")
    args = parser.parse_args()
    {"metadata": cmd_metadata, "resolve": cmd_resolve}[args.command](args)


if __name__ == "__main__":
    main()

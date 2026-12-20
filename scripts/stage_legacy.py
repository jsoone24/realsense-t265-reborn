#!/usr/bin/env python3
"""Stage the tested SDK, headers and Viewer into a project-local prefix."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
VERSION = "2.50.0"
build = ROOT / "build" / f"legacy-{VERSION}"
source = ROOT / ".deps/src" / f"librealsense-{VERSION}"
prefix = ROOT / "install" / f"legacy-{VERSION}"
files = []
files.extend((p, prefix / "python" / p.name) for p in (build / "wrappers/python").glob("pyrealsense2*.so*"))
for directory in [build, build / "src/gl"]:
    files.extend((p, prefix / "lib" / p.name) for p in directory.glob("librealsense*.so*"))
for relative in ["tools/realsense-viewer/realsense-viewer", "tools/enumerate-devices/rs-enumerate-devices",
                 "tools/recorder/rs-record", "tools/convert/rs-convert"]:
    files.append((build / relative, prefix / "bin" / Path(relative).name))
files.extend((p, prefix / "lib" / p.name) for p in
             (ROOT / ".deps/sysroot/usr/lib/x86_64-linux-gnu").glob("libglfw.so*"))
for src, dst in files:
    if not src.exists():
        raise FileNotFoundError(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink():
        dst.unlink()
    shutil.copy2(src, dst, follow_symlinks=False)
shutil.copytree(source / "include/librealsense2", prefix / "include/librealsense2", dirs_exist_ok=True)
notices = prefix / "share/licenses"
notices.mkdir(parents=True, exist_ok=True)
shutil.copy2(source / "LICENSE", notices / "librealsense-LICENSE")
shutil.copy2(ROOT / ".deps/sysroot/usr/share/doc/libglfw3/copyright", notices / "glfw-copyright")
manifest = {str(dst.relative_to(prefix)): hashlib.sha256(dst.read_bytes()).hexdigest()
            for _, dst in files if not dst.is_symlink()}
(prefix / "staging-manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
print(f"Staged {len(files)} artifacts and public SDK headers to {prefix}")

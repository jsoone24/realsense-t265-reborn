#!/usr/bin/env python3
"""Read-only X11 window probe (ctypes libX11; no xwininfo/xdotool needed).

Lists windows (top level and a few levels below) with name, _NET_WM_PID and geometry, optionally
filtered by PID or name substring, and can save a PNG capture of the first match
using XGetImage. The capture shows what the X server holds for that window; it is
window-creation/render evidence, not a user's visual confirmation.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
from pathlib import Path
import struct
import sys
import zlib

Window = ctypes.c_ulong
Atom = ctypes.c_ulong


class XWindowAttributes(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("border_width", ctypes.c_int), ("depth", ctypes.c_int), ("visual", ctypes.c_void_p),
                ("root", Window), ("class_", ctypes.c_int), ("bit_gravity", ctypes.c_int),
                ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
                ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
                ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong), ("map_installed", ctypes.c_int),
                ("map_state", ctypes.c_int), ("all_event_masks", ctypes.c_long),
                ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
                ("override_redirect", ctypes.c_int), ("screen", ctypes.c_void_p)]


class XImage(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
                ("format", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte)),
                ("byte_order", ctypes.c_int), ("bitmap_unit", ctypes.c_int),
                ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int), ("depth", ctypes.c_int),
                ("bytes_per_line", ctypes.c_int), ("bits_per_pixel", ctypes.c_int),
                ("red_mask", ctypes.c_ulong), ("green_mask", ctypes.c_ulong), ("blue_mask", ctypes.c_ulong)]


def load_x11():
    x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XDefaultRootWindow.restype = Window
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XQueryTree.argtypes = [ctypes.c_void_p, Window, ctypes.POINTER(Window), ctypes.POINTER(Window),
                             ctypes.POINTER(ctypes.POINTER(Window)), ctypes.POINTER(ctypes.c_uint)]
    x.XGetWindowAttributes.argtypes = [ctypes.c_void_p, Window, ctypes.POINTER(XWindowAttributes)]
    x.XInternAtom.restype = Atom
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XGetWindowProperty.argtypes = [ctypes.c_void_p, Window, Atom, ctypes.c_long, ctypes.c_long, ctypes.c_int,
                                     Atom, ctypes.POINTER(Atom), ctypes.POINTER(ctypes.c_int),
                                     ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                                     ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))]
    x.XGetImage.restype = ctypes.POINTER(XImage)
    x.XGetImage.argtypes = [ctypes.c_void_p, Window, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
                            ctypes.c_ulong, ctypes.c_int]
    x.XFree.argtypes = [ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    return x


def get_property(x, display, window, name: str, kind: str) -> bytes | None:
    atom = x.XInternAtom(display, name.encode(), 1)
    if not atom:
        return None
    actual, fmt, count, after = Atom(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
    data = ctypes.POINTER(ctypes.c_ubyte)()
    req = x.XInternAtom(display, kind.encode(), 0) if kind != "AnyPropertyType" else 0
    if x.XGetWindowProperty(display, window, atom, 0, 1024, 0, req, ctypes.byref(actual), ctypes.byref(fmt),
                            ctypes.byref(count), ctypes.byref(after), ctypes.byref(data)) != 0 or not data:
        return None
    unit = {8: 1, 16: ctypes.sizeof(ctypes.c_short), 32: ctypes.sizeof(ctypes.c_long)}.get(fmt.value, 1)
    raw = ctypes.string_at(data, count.value * unit)
    x.XFree(data)
    return raw


def children_of(x, display, parent):
    r, p, children, n = Window(), Window(), ctypes.POINTER(Window)(), ctypes.c_uint()
    if not x.XQueryTree(display, parent, ctypes.byref(r), ctypes.byref(p), ctypes.byref(children), ctypes.byref(n)):
        return []
    result = [children[i] for i in range(n.value)]
    if children:
        x.XFree(children)
    return result


def windows(x, display, max_depth: int = 3):
    """Walk the tree a few levels: a reparenting WM (e.g. WSLg Weston XWM) nests clients in frames."""
    found = []
    stack = [(w, 1) for w in children_of(x, display, x.XDefaultRootWindow(display))]
    while stack:
        w, level = stack.pop(0)
        attrs = XWindowAttributes()
        x.XGetWindowAttributes(display, w, ctypes.byref(attrs))
        name = get_property(x, display, w, "_NET_WM_NAME", "UTF8_STRING") or \
            get_property(x, display, w, "WM_NAME", "AnyPropertyType") or b""
        pid_raw = get_property(x, display, w, "_NET_WM_PID", "CARDINAL")
        pid = struct.unpack("L", pid_raw[:ctypes.sizeof(ctypes.c_long)])[0] if pid_raw else None
        found.append({"id": hex(w), "level": level, "name": name.decode(errors="replace"), "pid": pid,
                      "map_state": {0: "unmapped", 1: "unviewable", 2: "viewable"}.get(attrs.map_state),
                      "x": attrs.x, "y": attrs.y, "width": attrs.width, "height": attrs.height,
                      "depth": attrs.depth, "_w": w})
        if level < max_depth:
            stack.extend((c, level + 1) for c in children_of(x, display, w))
    return found


def write_png(path: Path, width: int, height: int, rgb: bytes) -> None:
    rows = b"".join(b"\x00" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def capture(x, display, win: dict, path: Path) -> dict:
    image = x.XGetImage(display, win["_w"], 0, 0, win["width"], win["height"], ~0 & 0xffffffffffffffff, 2)
    if not image:
        return {"capture": "XGetImage failed"}
    img = image.contents
    if img.bits_per_pixel != 32:
        return {"capture": f"unsupported bits_per_pixel {img.bits_per_pixel}"}
    raw = ctypes.string_at(img.data, img.bytes_per_line * img.height)
    width, height, stride = img.width, img.height, img.bytes_per_line
    rgb = bytearray(width * height * 3)
    for y in range(height):
        row = raw[y * stride:y * stride + width * 4]
        rgb[y * width * 3:(y + 1) * width * 3] = bytes(b for i in range(0, len(row), 4)
                                                       for b in (row[i + 2], row[i + 1], row[i]))
    x.XFree(img.data)
    x.XFree(image)
    write_png(path, width, height, bytes(rgb))
    colors = {bytes(rgb[i:i + 3]) for i in range(0, len(rgb), 3 * 97)}
    return {"capture": str(path), "capture_size": [width, height],
            "sampled_distinct_colors": len(colors), "sampled_mean": sum(rgb) / max(len(rgb), 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, help="match _NET_WM_PID")
    parser.add_argument("--name", help="match window name substring")
    parser.add_argument("--screenshot", type=Path, help="PNG path for a capture of the first viewable match")
    args = parser.parse_args()
    x = load_x11()
    display = x.XOpenDisplay(None)
    if not display:
        print(json.dumps({"status": "NO_DISPLAY"}))
        sys.exit(3)
    try:
        found = windows(x, display)
        match = [w for w in found if (args.pid is None or w["pid"] == args.pid) and
                 (args.name is None or args.name in w["name"])]
        viewable = [w for w in match if w["map_state"] == "viewable" and w["width"] > 1]
        result = {"status": "FOUND" if viewable else "NOT_FOUND", "windows_scanned": len(found),
                  "matches": [{k: v for k, v in w.items() if k != "_w"} for w in match]}
        if viewable and args.screenshot:
            result.update(capture(x, display, max(viewable, key=lambda w: w["width"] * w["height"]),
                                  args.screenshot))
        print(json.dumps(result, indent=2))
        sys.exit(0 if viewable else 1)
    finally:
        x.XCloseDisplay(display)


if __name__ == "__main__":
    main()

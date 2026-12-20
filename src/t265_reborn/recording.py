"""Versioned, hash-checked NPZ/JSON recordings with no SDK, ROS or pickle dependency."""
import hashlib
import json
import os
from pathlib import Path
import numpy as np
from .model import Calibration, Pose, StereoFrame


def digest_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Recorder:
    def __init__(self, directory, calibration):
        self.path = Path(directory)
        self.path.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.calibration = calibration
        self.entries = []
        self.closed = False
        self.last_time = None
        self.clock = None
        header={"schema":1,"calibration":calibration.as_dict(),"calibration_hash":calibration.digest}
        (self.path/'session.json').write_text(json.dumps(header,allow_nan=False)+'\n')
        os.chmod(self.path/'session.json',0o600)

    def append(self, frame):
        if self.closed or len(self.entries) >= 10000:
            raise ValueError("Recorder closed or 10000 frame budget reached")
        if frame.calibration_hash != self.calibration.digest or frame.left.shape != (self.calibration.height,self.calibration.width):
            raise ValueError("Calibration mismatch")
        if self.last_time is not None and (frame.timestamp_s < self.last_time or frame.clock != self.clock):
            raise ValueError("Recording requires monotonic timestamps within one clock domain")
        name = f"{len(self.entries):06d}.npz"
        item = {"file": name, "sha256": "", "timestamp_s": frame.timestamp_s,
                "clock": frame.clock, "sequence": frame.sequence, "calibration_hash": frame.calibration_hash,
                "pose": frame.pose.as_dict() if frame.pose else None, "receive_ns": frame.receive_ns,
                "imu": frame.imu, "provenance": frame.provenance}
        # Reject unsupported/nonfinite metadata before payload/state mutation.
        # Copy through JSON so a caller cannot mutate nested metadata while the
        # native image writer releases the GIL. Preserve the prior valid prefix.
        try:
            item = json.loads(json.dumps(item, allow_nan=False))
        except (TypeError, ValueError) as error:
            raise ValueError("Recording metadata requires finite JSON-compatible values") from error
        # Explicit mode, exclusive creation; keep partial recordings readable via recovery metadata.
        with (self.path/name).open("xb") as file:
            os.chmod(file.name, 0o600)
            np.savez_compressed(file, left=frame.left, right=frame.right)
        item['sha256'] = digest_file(self.path/name)
        with (self.path/'frames.jsonl').open('a') as journal:
            os.chmod(journal.name,0o600)
            journal.write(json.dumps(item,allow_nan=False)+'\n')
        self.entries.append(item)
        self.last_time, self.clock = frame.timestamp_s, frame.clock

    def close(self, complete=True):
        if self.closed:
            return
        manifest = {"schema": 1, "complete": complete, "calibration": self.calibration.as_dict(),
                    "calibration_hash": self.calibration.digest, "frames": self.entries}
        temporary = self.path/"manifest.partial.json"
        temporary.write_text(json.dumps(manifest, indent=2, allow_nan=False)+"\n")
        os.chmod(temporary, 0o600)
        temporary.replace(self.path/"manifest.json")
        self.closed = True

    def __enter__(self): return self
    def __exit__(self, kind, *_): self.close(complete=kind is None)


class RecordingSource:
    def __init__(self, directory, allow_partial=False):
        self.path = Path(directory)
        if (self.path/'manifest.json').exists():
            manifest=json.loads((self.path/'manifest.json').read_text())
        elif allow_partial:
            manifest=json.loads((self.path/'session.json').read_text())
            entries=[]
            journal=self.path/'frames.jsonl'
            lines=journal.read_text().splitlines() if journal.exists() else []
            for i,line in enumerate(lines):
                try:entries.append(json.loads(line))
                except json.JSONDecodeError:
                    if i!=len(lines)-1:raise ValueError('Corrupt journal before final entry')
            manifest.update(complete=False,frames=entries)
        else:
            raise ValueError('Incomplete recording; explicit allow_partial is required for recovery')
        if manifest["schema"] != 1 or (not manifest["complete"] and not allow_partial):
            raise ValueError("Unsupported or incomplete recording")
        self.calibration = Calibration(**manifest["calibration"])
        if self.calibration.digest != manifest["calibration_hash"]:
            raise ValueError("Calibration hash mismatch")
        self.entries = manifest["frames"]
        if len(self.entries)>10000:
            raise ValueError("Recording exceeds frame budget")

    def __iter__(self):
        previous = None
        clock = None
        for item in self.entries:
            meta = dict(item)
            name, checksum = meta.pop("file"), meta.pop("sha256")
            # Never allow a recording to read files outside its directory.
            if Path(name).name != name or not name.endswith(".npz"):
                raise ValueError("Invalid recording member")
            path = self.path/name
            if path.is_symlink() or digest_file(path) != checksum:
                raise ValueError("Recording data hash mismatch")
            with np.load(path, allow_pickle=False) as arrays:
                meta["pose"] = Pose(**meta["pose"]) if meta["pose"] else None
                frame = StereoFrame(arrays["left"], arrays["right"], **meta)
            if frame.calibration_hash != self.calibration.digest or frame.left.shape != (self.calibration.height,self.calibration.width):
                raise ValueError("Recording calibration mismatch")
            if previous is not None and (frame.timestamp_s < previous or frame.clock != clock):
                raise ValueError("Recording timestamp/clock discontinuity")
            previous, clock = frame.timestamp_s, frame.clock
            yield frame


"""Actual SDK software-bag session entry; no USB/camera/reset/calibration."""
import hashlib,json,sys
from pathlib import Path
from t265_reborn.sdk import SDKSource
bag=Path(sys.argv[1]);output=Path(sys.argv[2])
source=SDKSource(recording=bag,wait_s=2.)
with source:
    original_device,original_context=source.device,source.context
    try:source.__enter__()
    except RuntimeError as error:assert "new SDKSource" in str(error)
    else:raise AssertionError("Nested entry was accepted")
    assert source.device is original_device and source.context is original_context
    frames=list(source)
assert len(frames)==12
digest=source.calibration.digest
assert source.device is None and source.context is None and not source._owned_sensors
try:source.__enter__()
except RuntimeError as error:assert "new SDKSource" in str(error)
else:raise AssertionError("Closed source reentry was accepted")
again=[]
for _ in range(2):
    with SDKSource(recording=bag,wait_s=2.) as fresh:
        replay=list(fresh)
    assert len(replay)==12 and fresh.calibration.digest==digest
    assert fresh.device is None and fresh.context is None and not fresh._owned_sensors
    again.append(len(replay))
result={"status":"PASS_SOFTWARE_BAG_ENTRY_OWNERSHIP","first_frames":len(frames),"fresh_sessions_frames":again,"active_nested_entry_rejected_before_owner_replacement":True,"closed_entry_rejected":True,"native_owners_released":True,"bag_sha256":hashlib.sha256(bag.read_bytes()).hexdigest(),"camera_opened":False,"calibration_write":False,"sdk_reset":False}
output.write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))

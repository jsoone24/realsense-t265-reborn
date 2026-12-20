"""Explicit SDK integration regression; run with scripts/python_legacy.sh on real WSL."""
import json
import gc
import weakref
import numpy as np
from pathlib import Path
from t265_reborn.sdk import SDKSource
with SDKSource('build/tools/synthetic.bag') as source:
    owned_sensors=tuple(source._owned_sensors)
    assert owned_sensors, 'Source did not register queried native sensor owners'
    owned_devices=(source.device, source.playback)
    assert all(bool(owner) for owner in (*owned_sensors, *owned_devices))
    np.testing.assert_allclose(source.calibration.K_left,[[50,0,32],[0,50,24],[0,0,1]])
    np.testing.assert_allclose(source.calibration.T_right_left[:3,3],[-.064,0,0],atol=1e-7)
    np.testing.assert_allclose(source.calibration.T_pose_left[:3,:3],np.diag([1,-1,-1]),atol=1e-7)
    np.testing.assert_allclose(source.calibration.T_pose_left[:3,3],[.032,0,0],atol=1e-7)
    frames=list(source)
    assert [f.sequence for f in frames]==list(range(1,13))
    for f in frames:
        assert (f.left==f.sequence+1).all() and (f.right==f.sequence+2).all()
        assert f.pose is not None and abs(f.pose.timestamp_s-f.timestamp_s)<.015
    assert source.dropped==0 and not source.errors
    assert source.received_counts['stream.gyro:0']==12
    assert source.received_counts['stream.accel:0']==12
    result={'status':'PASS','frames':len(frames),'aligned_pose':sum(f.pose is not None for f in frames),
        'calibration':source.calibration.digest,'calibration_values':source.calibration.as_dict(),
        'callback_max_ms':source.callback_max_ms,
        'dropped':source.dropped,'counts':source.received_counts,'errors':source.errors}
assert source._owned_sensors==[] and source.device is None and source.playback is None and source.context is None
assert all(not bool(owner) for owner in (*owned_sensors, *owned_devices)), 'Source left an owned native wrapper valid after close'
result['owned_native_handles_registered_and_released']=True
Path('private/diagnostics/python-sdk-roundtrip-final.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
reference=weakref.ref(source)
del source
gc.collect()
assert reference() is None, 'Native callback retained SDKSource after close'

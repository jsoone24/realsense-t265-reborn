"""Native ownership/GIL regression; software device only, no USB or firmware."""
import gc
import json
import sys
import threading
import weakref
import pyrealsense2 as rs

device=rs.software_device()
sensor=device.add_sensor('synthetic-owned-handle-release')
alias=device.query_sensors()[0]
entered,release=threading.Event(),threading.Event()
received=[]
callback_errors=[]
finished=threading.Event()
def callback(note):
    try:
        entered.set()
        if not release.wait(2):
            raise RuntimeError('Owner did not release the native callback')
        received.append(note.get_description())
    except BaseException as error:
        callback_errors.append(type(error).__name__ + ': ' + str(error))
    finally:
        finished.set()

reference=weakref.ref(callback)
sensor.set_notifications_callback(callback)
callback=None
note=rs.software_notification()
note.category=rs.notification_category.hardware_error
note.type=0
note.severity=rs.log_severity.warn
note.description='synthetic native owner teardown'
note.serialized_data='{}'
# Both setters used to retain temporary const-char buffers. Force allocation
# churn and check payload ownership before and during queued callback delivery.
for index in range(512):
    payload = str(index) * 64
assert note.description == 'synthetic native owner teardown'
assert note.serialized_data == '{}'
sensor.on_notification(note)
assert entered.wait(1),'Pending native callback did not enter'
interval=sys.getswitchinterval()
try:
    sys.setswitchinterval(1000.)
    # Any owned sensor/device wrapper may be the last native callback owner.
    # Make the pending callback ready before the first potentially blocking release.
    release.set()
    # Follow the real source contract: quiesce notifications before owners.
    # The physical pending-frame fixture separately exercises final device/GIL.
    alias.clear_notifications_callback()
    sensor.release_native()
    assert not sensor,'Released sensor wrapper still valid'
    assert alias.get_info(rs.camera_info.name)=='synthetic-owned-handle-release','Releasing one wrapper invalidated a different alias'
    alias.release_native()
    assert not alias
    sensor.release_native()
    alias.release_native()
    device.release_native()
finally:
    sys.setswitchinterval(interval)
assert not device
device.release_native()
gc.collect()
assert finished.wait(1),'Ready native callback did not complete within the bound'
assert not callback_errors,callback_errors
assert received==['synthetic native owner teardown'],received
assert reference() is None,'Native owners retained the old Python callback'
context=rs.context()
context.release_native()
context.release_native()
try:
    context.query_devices()
except RuntimeError:
    invalid_context_rejected=True
else:
    raise AssertionError('Invalid context remained callable')
print(json.dumps(dict(status='PASS_NATIVE_OWNED_RELEASE',pending_python_callback_completed=True,
    aliases_preserved=True,idempotent_release=True,invalid_context_rejected=invalid_context_rejected)))

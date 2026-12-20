"""Native SDK regression for queued Python notifications; no USB required.

The caller must bound the process with timeout. Keeping the GIL until replacing
or clearing a queued callback reproduces the old dispatcher/GIL deadlock.
"""
import argparse
import gc
import json
import sys
import threading
import weakref
import pyrealsense2 as rs


def check(mode):
    device = rs.software_device()
    sensor = device.add_sensor('synthetic-notification-release')
    received = []
    entered, release = threading.Event(), threading.Event()
    def callback(value):
        entered.set()
        if not release.wait(2):
            raise RuntimeError('Test owner did not release the active notification')
        received.append(value.get_description())
    reference = weakref.ref(callback)
    sensor.set_notifications_callback(callback)
    callback = None
    note = rs.software_notification()
    note.category = rs.notification_category.hardware_error
    note.type = 0
    note.severity = rs.log_severity.warn
    note.description = 'synthetic pending notification'
    note.serialized_data = '{}'
    interval = sys.getswitchinterval()
    try:
        sys.setswitchinterval(1000.)
        sensor.on_notification(note)
        assert entered.wait(1), 'Synthetic notification never entered its callback'
        # The callback is active but waits for this owner. Wake it while keeping
        # the GIL, then immediately call the blocking replacement/clear API.
        release.set()
        if mode == 'replace':
            sensor.set_notifications_callback(lambda value: None)
        sensor.clear_notifications_callback()
    finally:
        sys.setswitchinterval(interval)
    gc.collect()
    count_after_clear = len(received)
    sensor.on_notification(note)
    # Clearing again is a completion barrier for pending native notifications.
    sensor.clear_notifications_callback()
    assert len(received) == count_after_clear, 'Old callback delivered after clear returned'
    ready = threading.Event()
    sensor.set_notifications_callback(lambda value: ready.set())
    sensor.on_notification(note)
    assert ready.wait(1), 'Callback registration failed after clear'
    sensor.clear_notifications_callback()
    sensor = device = None
    gc.collect()
    assert reference() is None, 'Native owners retained the old Python callback after teardown'
    return {'mode': mode, 'old_callback_released_on_teardown': True,
            'post_clear_old_delivery': False, 'registration_after_clear': True,
            'callback_active_before_operation': True}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('replace', 'clear', 'both'), default='both')
    args = p.parse_args()
    modes = ('replace', 'clear') if args.mode == 'both' else (args.mode,)
    print(json.dumps({'status': 'PASS_SYNTHETIC_NOTIFICATIONS',
                      'cases': [check(mode) for mode in modes]}))

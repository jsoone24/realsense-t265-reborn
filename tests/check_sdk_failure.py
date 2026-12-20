"""Require the intended handled libusb error, not an arbitrary nonzero exit."""
import os
import subprocess
import sys

library, executable, mode = sys.argv[1:]
environment = dict(os.environ, LD_PRELOAD=library)
result = subprocess.run([executable, '--seconds', '1', '--cycles', '1'],
                        env=environment, capture_output=True, text=True, timeout=12)
expected = {'init': 'libusb_init failed: LIBUSB_ERROR_OTHER',
            'list': 'libusb_get_device_list failed: LIBUSB_ERROR_IO'}[mode]
assert result.returncode == 1, (result.returncode, result.stderr)
assert expected in result.stderr, result.stderr
print('PASS handled SDK ' + mode + ' failure')

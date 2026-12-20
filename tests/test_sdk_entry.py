
"""SDK source session ownership: reject stale/nested use before native context."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from t265_reborn.sdk import SDKSource

class SDKEntryOwnershipTests(unittest.TestCase):
    def test_close_before_entry_does_not_create_a_native_context(self):
        calls=[]
        def forbidden_context():
            calls.append(True)
            raise RuntimeError("unexpected native context")
        source=SDKSource(recording="unused-synthetic.bag")
        source.close()
        with patch.dict(sys.modules,{"pyrealsense2":SimpleNamespace(context=forbidden_context)}):
            with self.assertRaisesRegex(RuntimeError,"new SDKSource"):
                source.__enter__()
        self.assertFalse(calls)
        self.assertIsNone(source.context)

    def test_failed_entry_cannot_overwrite_its_native_owners_on_retry(self):
        calls=[]
        def failing_context():
            calls.append(True)
            raise RuntimeError("injected context failure")
        source=SDKSource(recording="unused-synthetic.bag")
        with patch.dict(sys.modules,{"pyrealsense2":SimpleNamespace(context=failing_context)}):
            with self.assertRaisesRegex(RuntimeError,"injected context failure"):
                source.__enter__()
            with self.assertRaisesRegex(RuntimeError,"new SDKSource"):
                source.__enter__()
        self.assertEqual(len(calls),1)
        self.assertIsNone(source.context)
        self.assertTrue(source.stop_event.is_set())
        source.close()

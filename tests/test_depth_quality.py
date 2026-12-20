from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
try:
    import numpy as np
    import cv2
    import _native  # noqa: F401
    HAVE_STACK = True
except ImportError:
    HAVE_STACK = False


@unittest.skipUnless(HAVE_STACK, "Use project venv and build/native for processing tests")
class BoundaryFilterTests(unittest.TestCase):
    def step(self):
        d = np.full((5, 40), 4.0, np.float32)
        d[:, :20] = 10.0  # near surface on the left, jump between x=19 and x=20
        return d, np.ones(d.shape, bool)

    def test_disc_band_removes_two_high_side_pixels_only(self):
        from t265_reborn.depth_quality import boundary_filter
        d, v = self.step()
        out = boundary_filter(d, v, 'disc_band')
        removed = sorted(set(np.nonzero(~out)[1].tolist()))
        self.assertEqual(removed, [18, 19])
        self.assertTrue(out[:, 20:].all())

    def test_edge_snap_stops_at_grey_edge_and_never_fills(self):
        from t265_reborn.depth_quality import boundary_filter
        d, v = self.step()
        edges = np.zeros(d.shape, bool)
        edges[:, 17] = True
        out = boundary_filter(d, v, 'edge_snap', edges)
        self.assertEqual(sorted(set(np.nonzero(~out)[1].tolist())), [18, 19])
        edges[:] = False
        edges[:, 19] = True  # stereo edge already on the image edge
        self.assertTrue(boundary_filter(d, v, 'edge_snap', edges).all())
        v2 = v.copy()
        v2[:, 30] = False
        self.assertFalse(boundary_filter(d, v2, 'disc_band')[:, 30].any())
        with self.assertRaises(ValueError):
            boundary_filter(d, v, 'edge_snap')
        with self.assertRaises(ValueError):
            boundary_filter(d, v, 'smooth')

    def test_small_or_relative_steps_are_not_jumps(self):
        from t265_reborn.depth_quality import boundary_filter
        d = np.full((3, 30), 20.0, np.float32)
        d[:, 15:] = 18.5  # 1.5 px < 2 px threshold
        self.assertTrue(boundary_filter(d, np.ones(d.shape, bool)).all())
        d[:, 15:] = 17.0  # 3 px < 0.2*20 = 4 px threshold
        self.assertTrue(boundary_filter(d, np.ones(d.shape, bool)).all())

    def test_drop_in_backend_on_synthetic_plane(self):
        cv2.setNumThreads(1)
        from t265_reborn.depth import StereoDepth
        from t265_reborn.depth_quality import BoundaryAwareStereoDepth
        from t265_reborn.sources import SyntheticSource
        source = SyntheticSource(frames=1)
        frame = next(iter(source))
        base = StereoDepth(source.calibration).compute(frame)
        for mode in ('disc_band', 'edge_snap'):
            q = BoundaryAwareStereoDepth(source.calibration, mode=mode, with_confidence=True)
            r = q.compute(frame)
            self.assertTrue(q.backend.endswith('+boundary-'+mode))
            self.assertFalse((r.valid & ~base.valid).any())
            self.assertTrue(np.array_equal(r.removed, base.valid & ~r.valid))
            np.testing.assert_array_equal(r.depth[r.valid], base.depth[r.valid])
            self.assertTrue(np.isnan(r.depth[~r.valid]).all())
            self.assertEqual(r.confidence.shape, r.depth.shape)
            self.assertTrue(((r.confidence >= 0) & (r.confidence <= 1)).all())
            self.assertFalse(r.confidence[~r.valid].any())
            self.assertIn('boundary', r.timing_ms)
            self.assertEqual(r.cloud().shape[1], 3)


if __name__ == '__main__':
    unittest.main()

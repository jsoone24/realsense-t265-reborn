"""Synthetic checks for the D4/D8 pre-insertion policies (no device, no private data)."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
try:
    import numpy as np
    import cv2
    import _native
    HAVE_STACK = True
except ImportError:
    HAVE_STACK = False

K = None


def plane(z=2., shape=(60, 80)):
    return np.full(shape, z, np.float32)


@unittest.skipUnless(HAVE_STACK, "Use project venv and build/native for processing tests")
class MapQualityTests(unittest.TestCase):
    def setUp(self):
        self.K = np.array([[60., 0, 39.5], [0, 60., 29.5], [0, 0, 1]])

    def test_reproject_matches_existing_rasterizer(self):
        from t265_reborn.geometry import cloud, rasterize_depth, transform
        from t265_reborn.map_quality import reproject
        rng = np.random.default_rng(3)
        d = rng.uniform(1, 3, (60, 80)).astype(np.float32)
        d[rng.random(d.shape) < .2] = np.nan
        T = np.eye(4); T[0, 3] = .03; T[2, 3] = -.02
        ours = reproject(d, self.K, T)
        ref = rasterize_depth(transform(cloud(d, self.K), T), self.K, d.shape, 50.)
        both = np.isfinite(ours) & np.isfinite(ref)
        self.assertTrue(np.array_equal(np.isfinite(ours), np.isfinite(ref)))
        self.assertLess(np.max(np.abs(ours[both]-ref[both])), 1e-4)
        self.assertTrue(np.allclose(reproject(d, self.K, np.eye(4)), d, equal_nan=True, atol=1e-5))

    def entry(self, depth, x=0., conf=3, epoch=0):
        from t265_reborn.map_quality import HistoryEntry
        T = np.eye(4); T[0, 3] = x
        return HistoryEntry(depth, T, conf, epoch, 0.)

    def scene(self, x):
        """Plane at 2 m seen from camera translated by x (optical x)."""
        return plane(2.)

    def test_static_scene_confirms_and_median_reduces_noise(self):
        from t265_reborn.map_quality import temporal_confirm
        rng = np.random.default_rng(1)
        noisy = lambda: plane(2.)+rng.normal(0, .03, (60, 80)).astype(np.float32)
        cur = self.entry(noisy())
        hist = [self.entry(noisy()) for _ in range(4)]
        out, info = temporal_confirm(cur, hist, self.K, .064, k=2, mode='median')
        self.assertTrue(info['fused'])
        self.assertGreater(info['confirmed_fraction'], .95)
        self.assertLess(np.nanstd(out-2), .8*np.nanstd(cur.depth-2))
        same, _ = temporal_confirm(cur, hist, self.K, .064, k=2, mode='current')
        ok = np.isfinite(same)
        self.assertTrue(np.array_equal(same[ok], cur.depth[ok]))

    def test_common_bias_is_not_removed(self):
        from t265_reborn.map_quality import temporal_confirm
        biased = [self.entry(plane(2.2)) for _ in range(5)]
        out, _ = temporal_confirm(biased[0], biased[1:], self.K, .064, k=2, mode='median')
        self.assertAlmostEqual(float(np.nanmedian(out)), 2.2, places=5)

    def test_rejections_low_confidence_epoch_and_pose_error(self):
        from t265_reborn.map_quality import temporal_confirm
        cur = self.entry(plane(2.))
        hist = [self.entry(plane(2.), conf=1), self.entry(plane(2.), epoch=1),
                self.entry(plane(2.), x=.0), self.entry(plane(2.), x=0.)]
        # pose error: claimed motion 1.5 m along z equivalent -> whole-frame disagreement
        bad = self.entry(plane(2.)); bad.T_world_rect[2, 3] = 1.5
        out, info = temporal_confirm(cur, hist+[bad], self.K, .064, k=2)
        self.assertEqual(info['rejected'], {'confidence': 1, 'epoch': 1, 'overlap': 0, 'disagreement': 1})
        self.assertEqual(info['history_used'], 2)
        low = self.entry(plane(2.), conf=1)
        out, info = temporal_confirm(low, hist, self.K, .064, k=2)
        self.assertEqual(info['reason'], 'fallback-low-confidence')
        self.assertTrue(np.array_equal(out, low.depth))
        out, info = temporal_confirm(cur, hist[:1], self.K, .064, k=2)
        self.assertEqual(info['reason'], 'fallback-insufficient-history')

    def test_moving_object_is_inconsistent_not_confirmed(self):
        from t265_reborn.map_quality import temporal_confirm
        cur_d = plane(2.); cur_d[20:30, 30:40] = 1.0  # new foreground object in current frame only
        out, info = temporal_confirm(self.entry(cur_d), [self.entry(plane(2.)) for _ in range(4)],
                                     self.K, .064, k=2)
        self.assertTrue(np.isnan(out[20:30, 30:40]).all())
        self.assertGreater(info['inconsistent_history_farther_fraction'], 0)
        self.assertTrue(np.isfinite(out[:10]).all())

    def test_voxel_confirm_requires_distinct_frames(self):
        from t265_reborn.map_quality import VoxelConfirm
        vc = VoxelConfirm(.1, k=2, window=3)
        a = np.array([[0.05, 0.05, 1.05], [0.05, 0.05, 1.06]])
        self.assertFalse(vc(a).any())  # two points, same frame: not confirmed
        self.assertTrue(vc(a[:1]).all())
        vc(np.array([[5., 5., 5.]])); vc(np.array([[5., 5., 5.]]))
        self.assertFalse(vc(a[:1]).any())  # outside window

    def test_policy_mapper_is_live_mapper_drop_in(self):
        from t265_reborn.live import LiveMapper, PacedSource, MemorySink
        from t265_reborn.map_quality import PolicyMapper
        from t265_reborn.sources import SyntheticSource
        cv2.setNumThreads(1)
        for policy in ((), ('confidence',), ('voxel-confirm',), ('temporal-confirm',)):
            sink = MemorySink()
            summary = LiveMapper(PacedSource(SyntheticSource(frames=10), speed=10.), sink, queue_size=8,
                                 mapper_factory=lambda p=policy: PolicyMapper(p, resolution=.08, max_nodes=200000,
                                                                              max_points=512, max_range=4.),
                                 map_period_s=.05).run(10)
            self.assertEqual(summary['errors'], [], policy)
            self.assertGreater(summary['counters']['integrated'], 0)
            self.assertTrue(sink.started['mapper_backend'].startswith('octomap-cpu+policy'))
        with self.assertRaises(ValueError):
            PolicyMapper(('bogus',))


if __name__ == '__main__':
    unittest.main()

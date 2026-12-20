"""CPU-only checks for point order, striding and invalid depths."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy is required for geometry")
class CloudProjectionTests(unittest.TestCase):
    def test_non_square_stride_preserves_pixel_coordinates(self):
        from t265_reborn.geometry import cloud

        depth = np.arange(15, dtype=np.float32).reshape(3, 5)
        depth[0, 2] = np.nan
        depth[2, 0] = -1
        depth[2, 4] = np.inf
        k = np.array([[2., 0., 1.], [0., 4., 1.], [0., 0., 1.]])
        actual = cloud(depth, k, stride=2)
        self.assertEqual(actual.dtype, np.float32)
        np.testing.assert_array_equal(actual, [[6., -1., 4.], [6., 3., 12.]])

    def test_empty_cloud_and_invalid_stride(self):
        from t265_reborn.geometry import cloud

        depth = np.zeros((4, 5))
        self.assertEqual(cloud(depth, np.eye(3)).shape, (0, 3))
        with self.assertRaises(ValueError):
            cloud(depth, np.eye(3), stride=0)

    def test_quaternion_normalization_and_invalid_input(self):
        from t265_reborn.geometry import quaternion_matrix

        np.testing.assert_array_equal(quaternion_matrix([0, 0, 0, 1.001]), np.eye(3))
        for q in ([0, 0, 0], [0, 0, 0, np.nan], [0, 0, 0, 0]):
            with self.assertRaises(ValueError):
                quaternion_matrix(q)

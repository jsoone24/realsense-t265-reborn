"""Known-transform and explicit-unavailability tests for the exploratory witness."""
import sys
from pathlib import Path
import unittest
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experiments'))
from research_integrity_vo import CONFIG,pnp_motion,synthetic_check


class ResearchIntegrityTests(unittest.TestCase):
    def test_nonplanar_known_motion_with_outliers(self):
        rng=np.random.default_rng(7)
        points=np.column_stack((rng.uniform(-1,1,80),rng.uniform(-.7,.7,80),rng.uniform(2,5,80)))
        K=np.array([[200.,0,211.5],[0,200.,199.5],[0,0,1.]])
        r=np.array([.02,-.04,.03]);t=np.array([.04,.01,-.03])
        pixels=cv2.projectPoints(points,r,t,K,None)[0].reshape(-1,2)
        pixels[-8:]+=30
        transform,info=pnp_motion(points,pixels,K)
        self.assertEqual(info['status'],'TRACKED')
        np.testing.assert_allclose(transform[:3,:3],cv2.Rodrigues(r)[0],atol=1e-6)
        np.testing.assert_allclose(transform[:3,3],t,atol=1e-6)
        self.assertGreaterEqual(info['inliers'],70)

    def test_unavailable_is_not_identity_success(self):
        transform,info=pnp_motion(np.empty((0,3)),np.empty((0,2)),np.eye(3))
        self.assertIsNone(transform)
        self.assertEqual(info['status'],'INSUFFICIENT_CORRESPONDENCES')

    def test_known_plane_depth_and_composition(self):
        cv2.setNumThreads(1)
        result=synthetic_check()
        self.assertEqual(result['segments'],1)
        self.assertLess(result['summary']['first_pose_alignment_ate_rmse_m'],.003)
        self.assertAlmostEqual(result['estimated_end_translation_m'][0],.057,delta=.003)


if __name__ == '__main__':
    unittest.main()

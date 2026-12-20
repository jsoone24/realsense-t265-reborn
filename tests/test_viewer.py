"""Optional GUI contract; processing and Nano CPU tests do not require Plotly."""
from types import SimpleNamespace
import unittest

try:
    import numpy as np
    import plotly
    HAVE_VIEW=True
except ImportError:
    HAVE_VIEW=False


@unittest.skipUnless(HAVE_VIEW, 'Use the optional view dependencies')
class ViewerEpochTests(unittest.TestCase):
    def setUp(self):
        self.frame=SimpleNamespace(left=np.zeros((2,2),np.uint8))
        self.depth=SimpleNamespace(depth=np.ones((2,2)),valid=np.ones((2,2),bool))
        self.trajectory=[[0.,0.,0.,0.],[1.,.1,0.,0.],[2.,10.,0.,0.],[3.,10.1,0.,0.]]

    def figure(self, **kwargs):
        from t265_reborn.viewer import build_figure
        return build_figure([self.frame],[self.depth],[],np.empty((0,3)),self.trajectory,**kwargs)

    def test_only_map_epoch_coordinates_share_the_3d_scene(self):
        figure=self.figure(trajectory_epochs=[0,0,1,1],map_epoch=1)
        poses=[trace for trace in figure.data if trace.type=='scatter3d']
        self.assertEqual(len(poses),1)
        np.testing.assert_allclose(poses[0].x,[10.,10.1])
        self.assertIn('epoch 1',poses[0].name)
        # The displayed map can lag the latest pose when verification rejects it.
        older=self.figure(trajectory_epochs=[0,0,1,1],map_epoch=0)
        trace=[trace for trace in older.data if trace.type=='scatter3d'][0]
        np.testing.assert_allclose(trace.x,[0.,.1])

    def test_missing_or_invalid_epoch_metadata_does_not_guess_alignment(self):
        self.assertFalse(any(trace.type=='scatter3d' for trace in self.figure(map_epoch=1).data))
        for epochs in ([0,1], [0,0,1,1.5], [0,0,1,-1]):
            with self.assertRaises(ValueError):self.figure(trajectory_epochs=epochs,map_epoch=1)
        # Existing callers without any epoch metadata remain a single unknown-epoch snapshot.
        legacy=[trace for trace in self.figure().data if trace.type=='scatter3d']
        self.assertEqual(len(legacy),1)
        self.assertIn('unknown',legacy[0].name)

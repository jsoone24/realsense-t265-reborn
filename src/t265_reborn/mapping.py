"""Bounded adapter around existing OctoMap; no pose estimation is performed here."""
import numpy as np
from .geometry import transform, world_rectified


class OctomapMapper:
    def __init__(self, resolution=.08, max_nodes=100000, max_range=8., max_points=2048):
        try:
            from . import _native
        except ImportError:
            import _native
        if not hasattr(_native,"LocalMap"):
            raise RuntimeError("Native module was built without optional OctoMap")
        if max_points<1 or max_points>4096:
            raise ValueError("max_points must be 1..4096")
        self.map=_native.LocalMap(resolution,max_nodes)
        self.max_range,self.max_points=max_range,max_points
        self.epoch=None
        self.parameters=(resolution,max_nodes)
        self.backend="octomap-cpu"

    def integrate(self, frame, depth, calibration, accepted=True, max_pose_age_s=.015):
        if not accepted:
            return {"integrated":False,"reason":"verification-rejected","backend":self.backend}
        if frame.pose is None or abs(frame.pose.timestamp_s-frame.timestamp_s)>max_pose_age_s:
            return {"integrated":False,"reason":"no-time-aligned-pose","backend":self.backend}
        if frame.pose.clock!=frame.clock:
            raise ValueError("Mismatched pose clock")
        reset_epoch = self.epoch is not None and self.epoch != frame.pose.epoch
        if reset_epoch:
            self.map=type(self.map)(*self.parameters)
        self.epoch=frame.pose.epoch
        points=self.select_points(depth)
        twc=world_rectified(frame.pose,calibration,depth.R_rect_left)
        points=transform(points,twc).astype(np.float32)
        result=dict(self.map.integrate(points,twc[:3,3].astype(np.float32).tolist(),self.max_range))
        # T_world_optical/epoch let display sinks place the same cloud without re-deriving poses.
        return {**result,"integrated":not result["reset_this_frame"],
                "reason":"capacity-reset" if result["reset_this_frame"] else "accepted",
                "epoch_reset":reset_epoch,"epoch":self.epoch,"T_world_optical":twc}

    def select_points(self, depth):
        # Overridable map-input selection hook (e.g. cuda_stereo.CudaMapInputMapper).
        points=depth.cloud()
        if len(points)>self.max_points:
            points=points[np.linspace(0,len(points)-1,self.max_points,dtype=int)]
        return points

    def occupied(self, limit=20000): return self.map.occupied(limit)

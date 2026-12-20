"""Optional geometric consistency check. A small residual is not proof of pose accuracy."""
from dataclasses import dataclass, asdict
import math
import time
import numpy as np
from .geometry import world_rectified, transform, project


@dataclass
class Verification:
    status: str
    reason: str
    tracks: int = 0
    median_px: float | None = None
    p95_px: float | None = None
    elapsed_ms: float = 0.
    backend: str = "opencv-lk-cpu/numpy-reprojection-cpu"
    def as_dict(self): return asdict(self)


class GeometricVerifier:
    def __init__(self, threshold_px=2., min_tracks=12, max_tracks=160):
        if not 0<threshold_px<100 or not 4<=min_tracks<=max_tracks<=1000:
            raise ValueError("Invalid verifier limits")
        self.threshold,self.min_tracks,self.max_tracks=threshold_px,min_tracks,max_tracks

    def check(self, previous, prior_depth, current, current_depth, calibration):
        import cv2
        start=time.perf_counter()
        def result(status,reason,**kwargs):
            return Verification(status,reason,elapsed_ms=(time.perf_counter()-start)*1000,**kwargs)
        if previous.pose is None or current.pose is None:
            return result('UNAVAILABLE','missing-pose')
        if previous.clock!=current.clock or previous.pose.epoch!=current.pose.epoch:
            return result('UNAVAILABLE','clock-or-pose-discontinuity')
        if current.timestamp_s<=previous.timestamp_s or current.timestamp_s-previous.timestamp_s>1:
            return result('UNAVAILABLE','invalid-time-gap')
        if any(abs(f.pose.timestamp_s-f.timestamp_s)>.015 for f in (previous,current)):
            return result('UNAVAILABLE','stale-pose')
        mask=(prior_depth.valid.astype(np.uint8)*255)
        points=cv2.goodFeaturesToTrack(prior_depth.left,maxCorners=self.max_tracks,
            qualityLevel=.01,minDistance=6,mask=mask,blockSize=5)
        if points is None:return result('UNAVAILABLE','no-texture')
        tracked,status,_=cv2.calcOpticalFlowPyrLK(prior_depth.left,current_depth.left,points,None,
            winSize=(21,21),maxLevel=2)
        if tracked is None:return result('UNAVAILABLE','tracking-failed')
        back,backstatus,_=cv2.calcOpticalFlowPyrLK(current_depth.left,prior_depth.left,tracked,None,
            winSize=(21,21),maxLevel=2)
        if back is None:return result('UNAVAILABLE','backtracking-failed')
        uv=points[:,0];observed=tracked[:,0]
        keep=status[:,0].astype(bool)&backstatus[:,0].astype(bool)&(np.linalg.norm(back[:,0]-uv,axis=1)<1.)
        h,w=prior_depth.depth.shape
        u=np.clip(np.rint(uv[:,0]).astype(int),0,w-1);v=np.clip(np.rint(uv[:,1]).astype(int),0,h-1)
        z=prior_depth.depth[v,u]
        keep &= np.isfinite(z)&(observed[:,0]>=0)&(observed[:,0]<w)&(observed[:,1]>=0)&(observed[:,1]<h)
        uv,observed,z=uv[keep],observed[keep],z[keep]
        k=prior_depth.K
        points3=np.column_stack(((uv[:,0]-k[0,2])*z/k[0,0],(uv[:,1]-k[1,2])*z/k[1,1],z))
        old=world_rectified(previous.pose,calibration,prior_depth.R_rect_left)
        new=world_rectified(current.pose,calibration,current_depth.R_rect_left)
        predicted,valid=project(transform(points3,np.linalg.inv(new)@old),current_depth.K)
        valid &= (predicted[:,0]>=0)&(predicted[:,0]<w)&(predicted[:,1]>=0)&(predicted[:,1]<h)
        residual=np.linalg.norm(predicted[valid]-observed[valid],axis=1)
        if len(residual)<self.min_tracks:return result('UNAVAILABLE','insufficient-tracks',tracks=len(residual))
        median=float(np.median(residual));p95=float(np.percentile(residual,95))
        return result('PASS' if median<=self.threshold else 'REJECT','reprojection-residual',
                      tracks=len(residual),median_px=median,p95_px=p95)


def update_verification_reference(previous, prior_depth, current, depth, verification):
    """Advance a reference without treating reseeding as map acceptance.

    A rejected/unavailable observation cannot approve its map insertion. Once
    an otherwise fresh same-world reference is over one second old, the
    invalid-gap observation may seed only the next comparison. Never bridge
    clocks, epochs, reverse time or stale poses. This is not pose correction.
    """
    if current.pose is None or abs(current.pose.timestamp_s-current.timestamp_s)>.015:
        return previous,prior_depth,False
    if verification is None or verification.status=='PASS':
        return current,depth,False
    if (previous is not None and previous.pose is not None
            and verification.status=='UNAVAILABLE' and verification.reason=='invalid-time-gap'
            and current.clock==previous.clock and current.pose.epoch==previous.pose.epoch
            and current.timestamp_s-previous.timestamp_s>1.):
        return current,depth,True
    return previous,prior_depth,False


class InspectionPolicy:
    """Identical public observations for every policy; no ground-truth input."""
    def __init__(self, mode='none', period=4, max_checks=10000, motion_m=.08, confidence=1, phase=0):
        if mode not in ('none','fixed','rule','always') or period<1 or max_checks<0:
            raise ValueError('Invalid policy')
        self.mode,self.period,self.max_checks=mode,period,max_checks
        self.motion,self.confidence=motion_m,confidence
        self.checked=0
        if not 0<=phase<period:raise ValueError('Invalid periodic phase')
        self.phase=phase

    def choose(self,index,previous,current):
        if previous is None:return False,'first-frame'
        if self.checked>=self.max_checks:return False,'inspection-budget-exhausted'
        if self.mode=='none':return False,'disabled'
        if self.mode=='always':check=True
        elif self.mode=='fixed':check=index%self.period==self.phase
        else:
            check=current.pose is None or current.pose.confidence<=self.confidence
            if previous.pose is not None and current.pose is not None:
                check |= np.linalg.norm(current.pose.T_world_pose[:3,3]-previous.pose.T_world_pose[:3,3])>self.motion
        if check:self.checked+=1
        return bool(check),self.mode


@dataclass
class BudgetAction:
    executed: bool
    value: object = None
    elapsed_ms: float = 0.
    reason: str = ''


class ExtraComputeBudget:
    """Measured optional-work admission; running native calls cannot be preempted.

    Costs must come from a separate calibration/validation split. The estimate
    admits work; actual elapsed time, including failed work, spends the budget.
    Report overruns rather than claiming a hard deadline or equal total latency.
    """
    def __init__(self, limit_ms, estimated_ms):
        if not math.isfinite(limit_ms) or limit_ms < 0 or not estimated_ms:
            raise ValueError('Invalid optional compute budget')
        if any(not isinstance(k,str) or not k or not math.isfinite(v) or v <= 0
               for k,v in estimated_ms.items()):
            raise ValueError('Invalid action cost estimate')
        self.limit_ms=float(limit_ms)
        self.estimated_ms=dict(estimated_ms)
        self.spent_ms=0.
        self.executed={k:0 for k in estimated_ms}
        self.denied={k:0 for k in estimated_ms}
        self.overrun_actions=0

    def account(self, elapsed_ms):
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
            raise ValueError('Invalid measured optional cost')
        self.spent_ms+=elapsed_ms

    def run(self, action, function):
        estimate=self.estimated_ms[action]
        if self.spent_ms+estimate > self.limit_ms:
            self.denied[action]+=1
            return BudgetAction(False,reason='estimated-cost-exceeds-remaining-budget')
        start=time.perf_counter()
        try:
            value=function()
        finally:
            elapsed=(time.perf_counter()-start)*1000
            self.account(elapsed)
            self.executed[action]+=1
            if self.spent_ms > self.limit_ms:self.overrun_actions+=1
        return BudgetAction(True,value,elapsed,'executed')

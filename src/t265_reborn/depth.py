"""OpenCV stereo reuse with explicit rectified geometry and invalid pixels."""
from dataclasses import dataclass
import time
import numpy as np
from .geometry import cloud


@dataclass
class DepthResult:
    left: np.ndarray
    right: np.ndarray
    disparity: np.ndarray  # x_left - x_right, pixels
    depth: np.ndarray  # Z-depth in rectified left camera, metres; invalid = NaN
    valid: np.ndarray
    K: np.ndarray
    R_rect_left: np.ndarray
    baseline_m: float
    backend: str
    timing_ms: dict

    def cloud(self, stride=1):
        return cloud(self.depth, self.K, stride)


class StereoDepth:
    def __init__(self, calibration, disparities=32, block_size=5, max_depth=8., lr_check=True, depth_converter=None, fisheye_fov_degrees=90.):
        import cv2
        if disparities < 16 or disparities % 16 or disparities >= calibration.width-16:
            raise ValueError("Disparities must be a multiple of 16 smaller than width-16")
        if block_size < 3 or block_size > 21 or block_size % 2 == 0 or not 0 < max_depth <= 50:
            raise ValueError("Invalid stereo settings")
        self.c, self.max_depth, self.lr_check = calibration, max_depth, lr_check
        self.depth_converter=depth_converter
        self.backend = "opencv-sgbm-cpu/"+(depth_converter.backend if depth_converter else "native-depth-cpu")
        size = (calibration.width, calibration.height)
        c = calibration
        r, t = c.T_right_left[:3, :3], c.T_right_left[:3, 3]
        if c.distortion == "kannala_brandt4":
            if not np.isfinite(fisheye_fov_degrees) or not 30 <= fisheye_fov_degrees <= 120:
                raise ValueError("Fisheye vertical FOV must be between 30 and 120 degrees")
            # Keep calibrated stereo rotations, but choose an explicit forward
            # view. OpenCV's boundary-derived projection can cross the 90-degree
            # ray singularity for T265; resizing then changes the view itself.
            R1,R2,_,_,_ = cv2.fisheye.stereoRectify(c.K_left,c.D_left,c.K_right,c.D_right,
                size,r,t,flags=cv2.CALIB_ZERO_DISPARITY,newImageSize=size,balance=0.,fov_scale=1.)
            focal=c.height/(2*np.tan(np.deg2rad(fisheye_fov_degrees)/2))
            P1=np.array([[focal,0,(c.width-1)/2,0],
                         [0,focal,(c.height-1)/2,0],[0,0,1,0]],dtype=float)
            P2=P1.copy()
            rectified_translation=R2@t
            if abs(rectified_translation[1])>1e-5 or abs(rectified_translation[2])>1e-5:
                raise ValueError("This backend requires horizontal rectified translation")
            P2[0,3]=rectified_translation[0]*focal
            self.fisheye_fov_degrees=float(fisheye_fov_degrees)
            make_map = cv2.fisheye.initUndistortRectifyMap
        else:
            R1,R2,P1,P2,_,_,_ = cv2.stereoRectify(c.K_left,None,c.K_right,None,size,r,t,
                flags=cv2.CALIB_ZERO_DISPARITY,alpha=0,newImageSize=size)
            make_map = cv2.initUndistortRectifyMap
        self.R1, self.K = R1, P1[:3, :3]
        self.baseline = -P2[0, 3] / P2[0, 0]
        self.offset = P1[0, 2]-P2[0, 2]
        if self.baseline <= 0 or abs(P2[1,3])>1e-5:
            raise ValueError("This backend requires horizontal left-to-right stereo")
        self.maps = [make_map(k,d,R,P,size,cv2.CV_32FC1) for k,d,R,P in
                     [(c.K_left,c.D_left if c.distortion!='none' else None,R1,P1),
                      (c.K_right,c.D_right if c.distortion!='none' else None,R2,P2)]]
        white = np.full((c.height,c.width),255,np.uint8)
        self.roi = [cv2.remap(white,*m,cv2.INTER_LINEAR)==255 for m in self.maps]
        self.left_matcher = cv2.StereoSGBM_create(minDisparity=0,numDisparities=disparities,
            blockSize=block_size,P1=8*block_size**2,P2=32*block_size**2,
            disp12MaxDiff=1,uniquenessRatio=10,speckleWindowSize=50,speckleRange=2,
            preFilterCap=31,mode=cv2.STEREO_SGBM_MODE_SGBM)
        self.right_matcher = cv2.StereoSGBM_create(minDisparity=1-disparities,numDisparities=disparities,
            blockSize=block_size,P1=8*block_size**2,P2=32*block_size**2,
            disp12MaxDiff=1,uniquenessRatio=10,speckleWindowSize=50,speckleRange=2,
            preFilterCap=31,mode=cv2.STEREO_SGBM_MODE_SGBM)
        self.disparities = disparities

    def compute(self, frame):
        import cv2
        try:
            from . import _native
        except ImportError:
            import _native
        if frame.calibration_hash!=self.c.digest or frame.left.shape!=(self.c.height,self.c.width):
            raise ValueError("Frame/calibration mismatch")
        begin=time.perf_counter()
        left,right=[cv2.remap(im,*m,cv2.INTER_LINEAR) for im,m in zip((frame.left,frame.right),self.maps)]
        rectify=time.perf_counter()
        d=self.left_matcher.compute(left,right).astype(np.float32)/16
        valid=(d>0)&self.roi[0]
        y,x=np.indices(d.shape)
        xr=np.rint(x-d).astype(np.int32)
        inside=(xr>=0)&(xr<d.shape[1]);xc=np.clip(xr,0,d.shape[1]-1)
        valid &= inside & self.roi[1][y,xc]
        if self.lr_check:
            dr=self.right_matcher.compute(right,left).astype(np.float32)/16
            valid &= (dr[y,xc] > -self.disparities) & (np.abs(d+dr[y,xc])<=1.5)
        stereo=time.perf_counter()
        converter=self.depth_converter or _native.depth_from_disparity
        z=converter(d,self.K[0,0],self.baseline,self.offset,self.max_depth)
        valid &= np.isfinite(z)
        z[~valid]=np.nan
        end=time.perf_counter()
        return DepthResult(left,right,d,z,valid,self.K,self.R1,self.baseline,self.backend,
            {"rectify":(rectify-begin)*1000,"stereo":(stereo-rectify)*1000,"depth":(end-stereo)*1000})

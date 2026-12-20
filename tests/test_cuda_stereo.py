"""CUDA stereo stages vs CPU references. Skips cleanly without a CUDA driver/cubin.

Tolerances below were fixed before the first GPU run of these tests:
remap/mask/cloud/map-input are exact; depth uses rtol 2e-6 (same as the
existing CudaDepth probe); the matcher must meet the CPU plane test bounds
(valid > 0.45, |median Z - 2 m| < 0.03) and keep >= 90% of valid pixels within
0.5 px of the true 8 px disparity.
"""
import ctypes
import os
from pathlib import Path
import sys
import threading
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
try:
    import numpy as np
    import cv2
    import _native
    HAVE_STACK=True
except ImportError:
    HAVE_STACK=False


def find_cubin():
    """Return the cubin for device 0 or None (no driver/device/cubin)."""
    try:
        driver=ctypes.CDLL('libcuda.so.1')
    except OSError:
        return None
    if driver.cuInit(0):return None
    device,major,minor=ctypes.c_int(),ctypes.c_int(),ctypes.c_int()
    if driver.cuDeviceGet(ctypes.byref(device),0):return None
    driver.cuDeviceGetAttribute(ctypes.byref(major),75,device)
    driver.cuDeviceGetAttribute(ctypes.byref(minor),76,device)
    folder=Path(os.environ.get('T265_CUDA_STEREO_CUBIN_DIR',ROOT/'build/cuda'))
    path=folder/f'stereo.sm{major.value}{minor.value}.cubin'
    return path if path.exists() else None


CUBIN=find_cubin() if HAVE_STACK else None


def kb4_calibration(width=160, height=120):
    from t265_reborn.model import Calibration
    k=np.array([[0.30*width,0,width/2-0.3],[0,0.30*width,height/2+0.2],[0,0,1.]])
    t=np.eye(4);t[0,3]=-.064
    r,_=cv2.Rodrigues(np.array([0.002,-0.003,0.001]));t[:3,:3]=r
    d=np.array([-0.003,0.04,-0.04,0.007])
    return Calibration(width,height,k,k.copy(),d,d.copy(),t,np.eye(4),distortion='kannala_brandt4')


@unittest.skipUnless(HAVE_STACK and CUBIN is not None,'CUDA driver/device and build/cuda/stereo.smXY.cubin required')
class CudaStereoTests(unittest.TestCase):
    def setUp(self):
        cv2.setNumThreads(1)
        from t265_reborn.sources import SyntheticSource
        self.source=SyntheticSource(frames=2)
        self.frame=next(iter(self.source))

    def stereo(self, calibration, *placement, **kwargs):
        from t265_reborn.cuda_stereo import CudaStereo
        return CudaStereo(calibration,CUBIN,*placement,**kwargs)

    def test_remap_matches_opencv_exactly(self):
        from t265_reborn.model import StereoFrame
        c=kb4_calibration()
        rng=np.random.default_rng(3)
        frame=StereoFrame(rng.integers(0,256,(c.height,c.width),dtype=np.uint8),
                          rng.integers(0,256,(c.height,c.width),dtype=np.uint8),0.,'test',0,c.digest)
        with self.stereo(c,'cuda','opencv-sgbm','cpu') as gpu:
            result=gpu.compute(frame)
            expected=[cv2.remap(im,*m,cv2.INTER_LINEAR) for im,m in zip((frame.left,frame.right),gpu.reference.maps)]
            self.assertTrue(np.array_equal(result.left,expected[0]))
            self.assertTrue(np.array_equal(result.right,expected[1]))
            # Arbitrary maps including borders, half-pixel ties and NaN.
            g=gpu.gpu;h,w=gpu.shape
            mx=rng.uniform(-3,w+3,(h,w)).astype(np.float32);my=rng.uniform(-3,h+3,(h,w)).astype(np.float32)
            mx[0,:8]=np.array([0.5,1.015625,-1,-0.5,w-1,w-0.5,np.nan,1e12],np.float32)/1
            mx[1,:4]=np.array([2+1/64,3+3/64,4+5/64,5-1/64],np.float32)
            for name,array in (('mapx_l',mx),('mapy_l',my)):g.h2d(gpu.buf[name],array)
            g.h2d(gpu.buf['raw_l'],np.ascontiguousarray(frame.left))
            gpu._remap();g.synchronize()
            out=np.empty((h,w),np.uint8);g.d2h(out,gpu.buf['rect_l'])
            np.testing.assert_array_equal(out,cv2.remap(frame.left,mx,my,cv2.INTER_LINEAR))

    def test_cpu_matcher_gpu_geometry_matches_stereodepth(self):
        from t265_reborn.depth import StereoDepth
        from t265_reborn.geometry import cloud
        from t265_reborn.mapping import OctomapMapper
        reference=StereoDepth(self.source.calibration).compute(self.frame)
        with self.stereo(self.source.calibration,'cpu','opencv-sgbm','cuda',full_cloud=True,map_points=512) as gpu:
            result=gpu.compute(self.frame)
        np.testing.assert_array_equal(result.valid,reference.valid)
        np.testing.assert_allclose(result.depth,reference.depth,rtol=2e-6,equal_nan=True)
        np.testing.assert_array_equal(result.disparity,reference.disparity)
        np.testing.assert_array_equal(result.points,cloud(result.depth,result.K))
        mapper=OctomapMapper(max_points=512)
        np.testing.assert_array_equal(result.map_points,mapper.select_points(result))
        self.assertIn('cuda-mask-depth',result.backend);self.assertIn('opencv-sgbm-cpu',result.backend)

    def test_validate_kernel_matches_reference_both_conventions(self):
        from t265_reborn.cuda_stereo import validate_depth_cpu
        c=kb4_calibration()
        rng=np.random.default_rng(11)
        h,w=c.height,c.width
        with self.stereo(c,'cuda','cuda-sgm','cuda') as gpu:
            g=gpu.gpu
            for sign,rmin,tol in ((1.,-.5,1.),(-1.,-32.,1.5)):
                d=rng.uniform(-2,40,(h,w)).astype(np.float32);d[rng.random((h,w))<.1]=-1
                d.flat[:5]=[np.nan,0,gpu.offset,.25,31.5]
                dr=(sign*np.rint(d+rng.integers(-2,3,(h,w)))).astype(np.float32);dr[rng.random((h,w))<.1]=-1 if sign>0 else -33
                gpu.lr=(sign,rmin,tol)
                g.h2d(gpu.buf['d_l'],d);g.h2d(gpu.buf['d_r'],dr)
                gpu._validate();gpu._cloud();g.synchronize()
                z=np.empty((h,w),np.float32);v=np.empty((h,w),np.uint8)
                g.d2h(z,gpu.buf['depth']);g.d2h(v,gpu.buf['valid'])
                ez,ev=validate_depth_cpu(d,dr,gpu.reference.roi[0],gpu.reference.roi[1],True,sign,rmin,tol,
                                         gpu.K[0,0],gpu.baseline,gpu.offset,gpu.max_depth)
                np.testing.assert_array_equal(v.astype(bool),ev)
                np.testing.assert_allclose(z,ez,rtol=2e-6,equal_nan=True)
                self.assertGreater(ev.sum(),100)

    def test_sgm_known_plane(self):
        with self.stereo(self.source.calibration,'cuda','cuda-sgm','cuda',full_cloud=True,map_points=512) as gpu:
            result=gpu.compute(self.frame)
            self.assertGreater(result.valid.mean(),.45)
            self.assertLess(abs(np.nanmedian(result.depth)-2),.03)
            self.assertGreaterEqual(np.mean(np.abs(result.disparity[result.valid]-8)<=.5),.9)
            self.assertTrue(np.isnan(result.depth[~result.valid]).all())
            self.assertEqual(result.backend,'cuda-remap+cuda-census9x7-sgm8p+cuda-mask-depth+cuda-cloud+cuda-map-input512')
            error=[]
            worker=threading.Thread(target=lambda:error.append(self._raises(gpu.compute,self.frame)))
            worker.start();worker.join()
            self.assertTrue(error[0])
        with self.stereo(self.source.calibration,'cuda','cuda-sgm','cuda',max_depth=1) as gpu:
            self.assertFalse(gpu.compute(self.frame).valid.any())
        with self.stereo(self.source.calibration,'cuda','cuda-sgm','cpu',paths=4) as gpu:
            result=gpu.compute(self.frame)
            self.assertLess(abs(np.nanmedian(result.depth)-2),.03)

    def test_hot_path_matches_full_result(self):
        with self.stereo(self.source.calibration,'cuda','cuda-sgm','cuda',map_points=512) as gpu:
            full=gpu.compute(self.frame)
            hot=gpu.compute_map_input(self.frame,with_depth=True)
            np.testing.assert_array_equal(hot.map_points,full.map_points)
            np.testing.assert_array_equal(hot.valid,full.valid)
            np.testing.assert_array_equal(hot.depth,full.depth)
            self.assertEqual(hot.valid_count,int(full.valid.sum()))
            self.assertIsNone(gpu.compute_map_input(self.frame).depth)
        with self.stereo(self.source.calibration,'cpu','opencv-sgbm','cuda',map_points=512) as gpu:
            with self.assertRaises(RuntimeError):gpu.compute_map_input(self.frame)

    def _raises(self, function, *args):
        try:function(*args)
        except RuntimeError:return True
        return False

    def test_explicit_failures_without_fallback(self):
        from t265_reborn.cuda_stereo import CudaStereo, CudaMapInputMapper
        with self.assertRaises((OSError,FileNotFoundError)):
            CudaStereo(self.source.calibration,ROOT/'build/cuda/missing.cubin')
        with self.assertRaises(ValueError):
            CudaStereo(self.source.calibration,CUBIN,'cpu','opencv-sgbm','cpu')
        with self.stereo(self.source.calibration,'cuda','cuda-sgm','cuda') as gpu:
            result=gpu.compute(self.frame)
        with self.assertRaises(RuntimeError):CudaMapInputMapper(max_points=512).select_points(result)


if __name__=='__main__':
    unittest.main()

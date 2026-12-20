"""Rectified virtual-left ROS calibration; no SDK/device/DDS initialization."""
from dataclasses import replace
import unittest
import numpy as np

from t265_reborn.ros import depth_camera_info_fields, to_calibrated_depth
try:
    import cv2
    from t265_reborn.depth import StereoDepth
    from t265_reborn.sources import SyntheticSource
    from t265_reborn.model import Calibration, StereoFrame
    HAVE_STEREO=True
except ImportError:
    HAVE_STEREO=False
try:
    from rclpy.serialization import serialize_message, deserialize_message
    from sensor_msgs.msg import Image, CameraInfo
    HAVE_ROS=True
except ImportError:
    HAVE_ROS=False


@unittest.skipUnless(HAVE_STEREO,"Existing OpenCV/NumPy processing stack unavailable")
class RectifiedCalibrationTests(unittest.TestCase):
    def setUp(self):
        cv2.setNumThreads(1)
        self.source=SyntheticSource(frames=1)
        self.result=StereoDepth(self.source.calibration).compute(next(iter(self.source)))

    def test_left_projection_reconstructs_depth_ray_without_baseline_shift(self):
        fields=depth_camera_info_fields(self.result,1.9999999996,'test_rectified_optical')
        self.assertEqual(fields['stamp'],{'sec':2,'nanosec':0})
        self.assertEqual(fields['frame_id'],'test_rectified_optical')
        self.assertEqual((fields['height'],fields['width']),self.result.depth.shape)
        np.testing.assert_allclose(np.reshape(fields['k'],(3,3)),self.result.K)
        p=np.reshape(fields['p'],(3,4))
        np.testing.assert_allclose(p[:,:3],self.result.K)
        np.testing.assert_array_equal(p[:,3],np.zeros(3))
        y,x=np.argwhere(self.result.valid)[0]
        z=float(self.result.depth[y,x])
        point=np.linalg.inv(self.result.K)@np.array([x,y,1.])*z
        projected=p@np.r_[point,1.]
        np.testing.assert_allclose(projected[:2]/projected[2],[x,y],atol=1e-8)
        self.assertEqual(fields['d'],[0.]*5)
        np.testing.assert_array_equal(np.reshape(fields['r'],(3,3)),np.eye(3))
        self.assertEqual((fields['binning_x'],fields['binning_y']),(0,0))

    def test_corrected_forward_fisheye_is_a_new_virtual_camera(self):
        width,height=212,200
        k=np.array([[102.,0,105.5],[0,102.,99.5],[0,0,1.]])
        d=np.array([.01,-.005,0.,0.])
        t=np.eye(4)
        angle=.025
        t[:3,:3]=[[np.cos(angle),-np.sin(angle),0],[np.sin(angle),np.cos(angle),0],[0,0,1]]
        t[:3,3]=[-.06,.005,0]
        c=Calibration(width,height,k,k,d,d,t,np.eye(4),'kannala_brandt4')
        noise=np.random.default_rng(3).integers(0,256,(height,width),dtype=np.uint8)
        frame=StereoFrame(noise,noise,0.,'synthetic',0,c.digest)
        backend=StereoDepth(c)
        result=backend.compute(frame)
        self.assertFalse(np.allclose(result.R_rect_left,np.eye(3)))
        fields=depth_camera_info_fields(result,0.)
        np.testing.assert_allclose(np.reshape(fields['k'],(3,3)),
            [[100.,0,105.5],[0,100.,99.5],[0,0,1.]],atol=1e-10)
        self.assertNotEqual(fields['d'],c.D_left.tolist())
        self.assertEqual(fields['d'],[0.]*5)
        np.testing.assert_array_equal(np.reshape(fields['r'],(3,3)),np.eye(3))
        np.testing.assert_array_equal(np.reshape(fields['p'],(3,4))[:,3],np.zeros(3))

    def test_bad_geometry_frame_or_implicit_time_is_rejected(self):
        for invalid in [np.zeros((3,3)),np.full((3,3),np.nan),np.eye(4)]:
            with self.subTest(k=invalid.shape):
                with self.assertRaises(ValueError):
                    depth_camera_info_fields(replace(self.result,K=invalid),0.)
        for frame in ['', '/raw_optical',None]:
            with self.assertRaises(ValueError):depth_camera_info_fields(self.result,0.,frame)
        for stamp in [-1.,np.nan,np.inf]:
            with self.assertRaises(ValueError):depth_camera_info_fields(self.result,stamp)
        with self.assertRaises(ValueError):
            depth_camera_info_fields(replace(self.result,depth=np.zeros((0,2))),0.)

    @unittest.skipUnless(HAVE_ROS,"Optional Jazzy real message runtime unavailable")
    def test_real_jazzy_cdr_pair_preserves_pixels_projection_header_and_nan(self):
        image,info=to_calibrated_depth(self.result,1.9999999996,'virtual_left_optical')
        image=deserialize_message(serialize_message(image),Image)
        info=deserialize_message(serialize_message(info),CameraInfo)
        self.assertEqual(image.header,info.header)
        self.assertEqual(info.header.frame_id,'virtual_left_optical')
        self.assertEqual((info.header.stamp.sec,info.header.stamp.nanosec),(2,0))
        self.assertEqual((image.height,image.width),(info.height,info.width))
        self.assertEqual((image.encoding,image.is_bigendian,image.step),
                         ('32FC1',0,4*image.width))
        z=np.frombuffer(bytes(image.data),dtype='<f4').reshape(image.height,image.width)
        np.testing.assert_equal(z,self.result.depth)
        self.assertTrue(np.isnan(z).any())
        self.assertAlmostEqual(float(np.nanmedian(z)),2.,places=5)
        np.testing.assert_array_equal(np.asarray(info.k).reshape(3,3),self.result.K)
        np.testing.assert_array_equal(np.asarray(info.r).reshape(3,3),np.eye(3))
        np.testing.assert_array_equal(np.asarray(info.p).reshape(3,4)[:,:3],self.result.K)
        self.assertEqual(info.distortion_model,'plumb_bob')
        self.assertEqual(list(info.d),[0.]*5)
        self.assertEqual((info.roi.width,info.roi.height,info.roi.do_rectify),(0,0,False))
        self.assertEqual((info.binning_x,info.binning_y),(0,0))


if __name__=='__main__':
    unittest.main()

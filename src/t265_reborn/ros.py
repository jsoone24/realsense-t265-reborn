"""Optional ROS2/Jazzy adapter; core import never needs ROS. Explicit ROS timestamp required."""
import math
import numpy as np


def quaternion_xyzw(rotation):
    r=np.asarray(rotation,dtype=float)
    # Symmetric eigenproblem is stable for rotations near pi as well as identity.
    k=np.array([[r[0,0]-r[1,1]-r[2,2],r[1,0]+r[0,1],r[2,0]+r[0,2],r[2,1]-r[1,2]],
                [r[1,0]+r[0,1],r[1,1]-r[0,0]-r[2,2],r[2,1]+r[1,2],r[0,2]-r[2,0]],
                [r[2,0]+r[0,2],r[2,1]+r[1,2],r[2,2]-r[0,0]-r[1,1],r[1,0]-r[0,1]],
                [r[2,1]-r[1,2],r[0,2]-r[2,0],r[1,0]-r[0,1],np.trace(r)]])/3
    _,v=np.linalg.eigh(k);q=v[:,-1]
    return q if q[3]>=0 else -q


def stamp_fields(ros_timestamp_s):
    if not math.isfinite(ros_timestamp_s) or not 0<=ros_timestamp_s<2**31-1:
        raise ValueError('ROS stamp must be finite, nonnegative and fit int32 seconds')
    ns=round(ros_timestamp_s*1e9)
    return {'sec':ns//1000000000,'nanosec':ns%1000000000}


def pose_fields(pose,ros_timestamp_s,frame_id='world'):
    return {'stamp':stamp_fields(ros_timestamp_s),'frame_id':frame_id,
            'position':pose.T_world_pose[:3,3].tolist(),
            'orientation_xyzw':quaternion_xyzw(pose.T_world_pose[:3,:3]).tolist(),
            'sensor_timestamp_s':pose.timestamp_s,'sensor_clock':pose.clock,
            'confidence':pose.confidence,'epoch':pose.epoch}


def to_pose_stamped(pose,ros_timestamp_s,frame_id='world'):
    from geometry_msgs.msg import PoseStamped
    fields=pose_fields(pose,ros_timestamp_s,frame_id);message=PoseStamped()
    message.header.frame_id=frame_id
    message.header.stamp.sec=fields['stamp']['sec'];message.header.stamp.nanosec=fields['stamp']['nanosec']
    message.pose.position.x,message.pose.position.y,message.pose.position.z=fields['position']
    message.pose.orientation.x,message.pose.orientation.y,message.pose.orientation.z,message.pose.orientation.w=fields['orientation_xyzw']
    return message


def to_depth_image(depth,ros_timestamp_s,frame_id='left_rectified_optical'):
    from sensor_msgs.msg import Image
    z=np.asarray(depth,dtype='<f4',order='C');stamp=stamp_fields(ros_timestamp_s)
    message=Image();message.header.frame_id=frame_id
    message.header.stamp.sec=stamp['sec'];message.header.stamp.nanosec=stamp['nanosec']
    message.height,message.width=z.shape;message.encoding='32FC1';message.is_bigendian=0
    message.step=4*z.shape[1];message.data=z.tobytes()
    return message


def depth_camera_info_fields(depth_result,ros_timestamp_s,frame_id='left_rectified_optical'):
    """Calibration of the already-rectified virtual left camera.

    This is not the raw fisheye CameraInfo: rectification has already been
    applied, so D=0/R=I and the left-camera projection has zero translation.
    Pixel rays and Z-depth use DepthResult.K in the declared optical frame.
    """
    z=np.asarray(depth_result.depth)
    k=np.asarray(depth_result.K,dtype=float)
    if z.ndim!=2 or min(z.shape)<1 or max(z.shape)>=2**32:
        raise ValueError('Depth must be a nonempty 2D image')
    if (k.shape!=(3,3) or not np.isfinite(k).all() or k[0,0]<=0 or k[1,1]<=0
            or not np.allclose(k[2],[0,0,1],atol=1e-9)
            or not np.allclose([k[0,1],k[1,0]],[0,0],atol=1e-9)):
        raise ValueError('Rectified depth requires finite pinhole intrinsics')
    if not isinstance(frame_id,str) or not frame_id or frame_id.startswith('/'):
        raise ValueError('An explicit relative optical frame ID is required')
    projection=np.column_stack((k,np.zeros(3)))
    return {'stamp':stamp_fields(ros_timestamp_s),'frame_id':frame_id,
            'height':int(z.shape[0]),'width':int(z.shape[1]),
            'distortion_model':'plumb_bob','d':[0.]*5,
            'k':k.ravel().tolist(),'r':np.eye(3).ravel().tolist(),
            'p':projection.ravel().tolist(),'binning_x':0,'binning_y':0}


def to_depth_camera_info(depth_result,ros_timestamp_s,frame_id='left_rectified_optical'):
    """Optional real ROS message; caller supplies the same mapped image stamp."""
    from sensor_msgs.msg import CameraInfo
    fields=depth_camera_info_fields(depth_result,ros_timestamp_s,frame_id)
    message=CameraInfo()
    message.header.frame_id=fields['frame_id']
    message.header.stamp.sec=fields['stamp']['sec']
    message.header.stamp.nanosec=fields['stamp']['nanosec']
    for name in ('height','width','distortion_model','d','k','r','p','binning_x','binning_y'):
        setattr(message,name,fields[name])
    # Default ROI is the full image. No raw sensor binning/crop is advertised.
    return message


def to_calibrated_depth(depth_result,ros_timestamp_s,frame_id='left_rectified_optical'):
    """Image/CameraInfo pair with identical frame/stamp and no implicit clock."""
    info=to_depth_camera_info(depth_result,ros_timestamp_s,frame_id)
    image=to_depth_image(depth_result.depth,ros_timestamp_s,frame_id)
    return image,info

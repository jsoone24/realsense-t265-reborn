"""Coordinate transforms shared by mapping, stereo and residual evaluation."""
import numpy as np
from .model import rigid


def quaternion_matrix(xyzw):
    q = np.asarray(xyzw, dtype=float)
    norm = np.linalg.norm(q) if q.shape == (4,) and np.isfinite(q).all() else np.nan
    if not np.isclose(norm, 1, atol=.01):
        raise ValueError("Expected unit quaternion ordered x,y,z,w")
    x, y, z, w = q / norm
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def transform(points, T_destination_source):
    t = rigid(T_destination_source)
    p = np.asarray(points)
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError("Expected Nx3 points")
    return p @ t[:3, :3].T + t[:3, 3]


def project(points, K):
    p = np.asarray(points, dtype=float)
    valid = np.isfinite(p).all(axis=1) & (p[:, 2] > 0)
    uv = np.full((len(p), 2), np.nan)
    h = p[valid] @ np.asarray(K).T
    uv[valid] = h[:, :2] / h[:, 2:3]
    return uv, valid


def cloud(depth, K, stride=1):
    if stride < 1:
        raise ValueError("Stride must be positive")
    z = depth[::stride, ::stride]
    valid = np.isfinite(z) & (z > 0)
    # Build one coordinate axis per dimension instead of two dense image grids.
    v = np.arange(0, depth.shape[0], stride)[:, None]
    u = np.arange(0, depth.shape[1], stride)[None, :]
    values = z[valid]
    x = (np.broadcast_to(u, z.shape)[valid] - K[0, 2]) * values / K[0, 0]
    y = (np.broadcast_to(v, z.shape)[valid] - K[1, 2]) * values / K[1, 1]
    return np.column_stack((x, y, values)).astype(np.float32)


def world_rectified(pose, calibration, R_rect_left):
    # T_world_pose * T_pose_left * T_left_rect. No guessed Y/Z sign flip.
    t = np.eye(4)
    t[:3, :3] = np.asarray(R_rect_left).T
    return pose.T_world_pose @ calibration.T_pose_left @ t


def rasterize_depth(points_camera, K, shape, max_depth=50.):
    """Nearest-pixel Z buffer in a declared camera; holes remain NaN.

    This does not fill missing measurements or establish a ground-truth surface.
    Points are already in this camera's optical coordinate frame.
    """
    k=np.asarray(K,dtype=float)
    if (k.shape!=(3,3) or not np.isfinite(k).all() or k[0,0]<=0 or k[1,1]<=0
            or not np.allclose(k[2],[0,0,1])):
        raise ValueError('Invalid raster camera intrinsics')
    if (len(shape)!=2 or any(type(x) is not int or not 1<=x<=4096 for x in shape)
            or not 0<max_depth<=50):
        raise ValueError('Invalid raster shape/depth limit')
    points=np.asarray(points_camera,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3:
        raise ValueError('Expected Nx3 optical points')
    height,width=shape
    uv,valid=project(points,k)
    valid &= ((points[:,2]<=max_depth) & np.isfinite(uv).all(axis=1)
              & (uv[:,0]>=-.5) & (uv[:,0]<width-.5)
              & (uv[:,1]>=-.5) & (uv[:,1]<height-.5))
    # Bound projected coordinates before integer conversion, including near-Z0.
    pixels=np.floor(uv[valid]+.5).astype(np.int64)
    depth=np.full(shape,np.inf,dtype=np.float64)
    np.minimum.at(depth,(pixels[:,1],pixels[:,0]),points[valid,2])
    depth[np.isinf(depth)]=np.nan
    return depth

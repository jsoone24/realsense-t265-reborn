"""Optional, explicit CUDA stereo stages through the CUDA Driver API.

No automatic CPU fallback: every stage runs where the configuration says and
the backend name lists each stage's implementation. Device code is a cubin
compiled for the device (Nano sm_53, RTX3070 sm_86; see
scripts/build_cuda_stereo.sh); no libcudart or PTX JIT is needed. One instance
owns one CUDA context and its buffers and must be used and closed on its
creating thread.

Stages (each selectable): rectification remap (OpenCV fixed-point bilinear
emulation, same maps as StereoDepth), a census/SGM matcher (a different
algorithm from OpenCV SGBM, not a port of it), validity masks + disparity->Z,
ordered point cloud and the OctomapMapper map-input selection.
"""
import ctypes as C
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import threading
import time
import numpy as np
from .depth import DepthResult, StereoDepth
from .mapping import OctomapMapper

KERNELS=('remap_bilinear_u8','census9x7','sgm_path','sgm_winner_left','sgm_winner_right','median3x3',
         'validate_depth','row_count','scan_rows','compact_cloud','subsample_points')
SGM_DIRECTIONS={4:((1,0),(-1,0),(0,1),(0,-1)),
                8:((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1))}


def cubin_for_device(root, major, minor):
    return Path(root)/f'stereo.sm{major}{minor}.cubin'


class DriverModule:
    """Thread-owned CUDA context, one module, named device/pinned buffers and events."""

    def __init__(self, cubin, kernels=KERNELS, device_index=0):
        begin=time.perf_counter()
        self.owner=threading.get_ident();self.closed=False
        self.context=C.c_void_p();self.module=C.c_void_p()
        self.device_buffers={};self.host_buffers={};self.events={};self.kernels={}
        self.driver=C.CDLL('libcuda.so.1')
        P=C.POINTER
        signatures={
            'cuInit':[C.c_uint],'cuDriverGetVersion':[P(C.c_int)],
            'cuDeviceGet':[P(C.c_int),C.c_int],'cuDeviceGetName':[C.c_char_p,C.c_int,C.c_int],
            'cuDeviceGetAttribute':[P(C.c_int),C.c_int,C.c_int],
            'cuCtxCreate_v2':[P(C.c_void_p),C.c_uint,C.c_int],'cuCtxDestroy_v2':[C.c_void_p],
            'cuCtxSynchronize':[],'cuModuleLoad':[P(C.c_void_p),C.c_char_p],'cuModuleUnload':[C.c_void_p],
            'cuModuleGetFunction':[P(C.c_void_p),C.c_void_p,C.c_char_p],
            'cuMemAlloc_v2':[P(C.c_uint64),C.c_size_t],'cuMemFree_v2':[C.c_uint64],
            'cuMemHostAlloc':[P(C.c_void_p),C.c_size_t,C.c_uint],'cuMemFreeHost':[C.c_void_p],
            'cuMemcpyHtoD_v2':[C.c_uint64,C.c_void_p,C.c_size_t],
            'cuMemcpyDtoH_v2':[C.c_void_p,C.c_uint64,C.c_size_t],
            'cuMemsetD8_v2':[C.c_uint64,C.c_ubyte,C.c_size_t],
            'cuLaunchKernel':[C.c_void_p]+[C.c_uint]*7+[C.c_void_p,P(C.c_void_p),C.c_void_p],
            'cuEventCreate':[P(C.c_void_p),C.c_uint],'cuEventDestroy_v2':[C.c_void_p],
            'cuEventRecord':[C.c_void_p,C.c_void_p],'cuEventSynchronize':[C.c_void_p],
            'cuEventElapsedTime':[P(C.c_float),C.c_void_p,C.c_void_p],
        }
        for name,args in signatures.items():
            function=getattr(self.driver,name);function.argtypes=args;function.restype=C.c_int
        try:
            path=Path(cubin).resolve(strict=True)
            if path.stat().st_size>2*1024*1024:raise ValueError('Stereo cubin exceeds 2MiB')
            self.call('cuInit',0)
            version=C.c_int();device=C.c_int();major=C.c_int();minor=C.c_int()
            self.call('cuDriverGetVersion',C.byref(version));self.call('cuDeviceGet',C.byref(device),device_index)
            name=C.create_string_buffer(128);self.call('cuDeviceGetName',name,len(name),device)
            self.call('cuDeviceGetAttribute',C.byref(major),75,device)
            self.call('cuDeviceGetAttribute',C.byref(minor),76,device)
            self.call('cuCtxCreate_v2',C.byref(self.context),0,device)
            self.call('cuModuleLoad',C.byref(self.module),str(path).encode())
            for kernel in kernels:
                handle=C.c_void_p();self.call('cuModuleGetFunction',C.byref(handle),self.module,kernel.encode())
                self.kernels[kernel]=handle
            self.info={'device':name.value.decode(),'driver_api':version.value,
                       'compute_capability':[major.value,minor.value],'cubin':path.name,
                       'cubin_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                       'module_initialization_ms':(time.perf_counter()-begin)*1000}
        except BaseException:
            self.close();raise

    def call(self, name, *args):
        code=getattr(self.driver,name)(*args)
        if code:raise RuntimeError(f'{name} failed with CUDA Driver API error {code}')

    def check_owner(self):
        if self.closed or threading.get_ident()!=self.owner:
            raise RuntimeError('CUDA stereo context is closed or used by another thread')

    def device(self, name, nbytes):
        if name in self.device_buffers:raise ValueError(f'Duplicate device buffer {name}')
        pointer=C.c_uint64();self.call('cuMemAlloc_v2',C.byref(pointer),max(int(nbytes),4))
        self.device_buffers[name]=(pointer,int(nbytes));return pointer

    def pinned(self, name, shape, dtype):
        dtype=np.dtype(dtype);nbytes=int(np.prod(shape))*dtype.itemsize
        pointer=C.c_void_p();self.call('cuMemHostAlloc',C.byref(pointer),max(nbytes,4),0)
        self.host_buffers[name]=pointer
        array=np.ctypeslib.as_array(C.cast(pointer,C.POINTER(C.c_ubyte)),shape=(max(nbytes,4),))[:nbytes]
        return array.view(dtype).reshape(shape)

    def h2d(self, device, array):
        self.call('cuMemcpyHtoD_v2',device,array.ctypes.data,array.nbytes)

    def d2h(self, array, device):
        self.call('cuMemcpyDtoH_v2',array.ctypes.data,device,array.nbytes)

    def memset(self, device, nbytes):
        self.call('cuMemsetD8_v2',device,0,nbytes)

    def launch(self, kernel, grid, block, *parameters):
        arguments=(C.c_void_p*len(parameters))(*[C.cast(C.byref(p),C.c_void_p) for p in parameters])
        self.call('cuLaunchKernel',self.kernels[kernel],*grid,*block,0,None,arguments,None)

    def record(self, name):
        if name not in self.events:
            event=C.c_void_p();self.call('cuEventCreate',C.byref(event),0);self.events[name]=event
        self.call('cuEventRecord',self.events[name],None)

    def elapsed(self, start, end):
        self.call('cuEventSynchronize',self.events[end])
        value=C.c_float();self.call('cuEventElapsedTime',C.byref(value),self.events[start],self.events[end])
        return float(value.value)

    def synchronize(self):self.call('cuCtxSynchronize')

    def close(self):
        if self.closed:return
        if threading.get_ident()!=self.owner:raise RuntimeError('Close CUDA context on its creating thread')
        errors=[]
        def release(name,value):
            code=getattr(self.driver,name)(value)
            if code:errors.append(f'{name}: {code}')
        for event in self.events.values():release('cuEventDestroy_v2',event)
        for pointer,_ in self.device_buffers.values():release('cuMemFree_v2',pointer)
        for pointer in self.host_buffers.values():release('cuMemFreeHost',pointer)
        if self.module.value:release('cuModuleUnload',self.module)
        if self.context.value:release('cuCtxDestroy_v2',self.context)
        self.events={};self.device_buffers={};self.host_buffers={}
        self.closed=True
        if errors:raise RuntimeError('CUDA cleanup failed: '+', '.join(errors))


def validate_depth_cpu(d_left, d_right, roi_left, roi_right, lr_check, right_sign, right_min, tolerance,
                       fx, baseline, offset, max_depth):
    """NumPy reference of the validate_depth kernel (StereoDepth semantics when
    right_sign=-1, right_min=-disparities, tolerance=1.5)."""
    try:
        from . import _native
    except ImportError:
        import _native
    d=np.asarray(d_left,np.float32)
    valid=(d>0)&roi_left
    y,x=np.indices(d.shape)
    with np.errstate(invalid='ignore'):  # NaN disparity is already invalid (d>0 fails)
        xr=np.rint(x-d).astype(np.int32)
    inside=(xr>=0)&(xr<d.shape[1]);xc=np.clip(xr,0,d.shape[1]-1)
    valid&=inside&roi_right[y,xc]
    if lr_check:
        r=np.asarray(d_right,np.float32)[y,xc]
        valid&=(r>right_min)&(np.abs(d-right_sign*r)<=tolerance)
    z=_native.depth_from_disparity(d,fx,baseline,offset,max_depth)
    valid&=np.isfinite(z)
    z[~valid]=np.nan
    return z,valid


@dataclass
class CudaDepthResult(DepthResult):
    points: object = None       # full ordered cloud computed on the GPU (None if not requested)
    map_points: object = None   # OctomapMapper-equivalent subsample computed on the GPU
    map_points_limit: int = 0
    gpu_timing_ms: dict = None

    def cloud(self, stride=1):
        if stride==1 and self.points is not None:return self.points
        return super().cloud(stride)


@dataclass
class MapInput:
    """Hot-path output: GPU-selected map input in the rectified left camera."""
    map_points: np.ndarray
    valid_count: int
    depth: object
    valid: object
    K: np.ndarray
    R_rect_left: np.ndarray
    backend: str
    timing_ms: dict
    map_points_limit: int


class CudaStereo:
    """compute(frame) -> DepthResult with explicitly placed stages.

    rectify: 'cuda' | 'cpu'; matcher: 'cuda-sgm' | 'opencv-sgbm';
    geometry: 'cuda' | 'cpu'. The SGM defaults (9x7 census, P1=10, P2=120,
    uniqueness 0.95, LR tolerance 1px, 3x3 median, 8 paths) follow libSGM's
    published defaults and were fixed before any measurement.
    """

    def __init__(self, calibration, cubin, rectify='cuda', matcher='cuda-sgm', geometry='cuda',
                 disparities=32, block_size=5, max_depth=8., fisheye_fov_degrees=90., paths=8,
                 P1=10, P2=120, uniqueness=.95, lr_check=True, lr_tolerance=1., median=True,
                 map_points=0, full_cloud=False):
        if rectify not in ('cuda','cpu') or matcher not in ('cuda-sgm','opencv-sgbm') or geometry not in ('cuda','cpu'):
            raise ValueError('Unknown stage placement')
        if rectify=='cpu' and matcher=='opencv-sgbm' and geometry=='cpu':
            raise ValueError('All-CPU placement is StereoDepth; use it directly')
        if paths not in SGM_DIRECTIONS or not 16<=disparities<=128 or disparities%16:
            raise ValueError('SGM requires 4/8 paths and 16..128 disparities (multiple of 16)')
        if not 0<P1<P2<=1000 or not 0<uniqueness<=1 or not 0<=lr_tolerance<=4:
            raise ValueError('Invalid SGM parameters')
        if not 0<=map_points<=4096 or (full_cloud or map_points) and geometry!='cuda':
            raise ValueError('GPU cloud/map input requires geometry=cuda and map_points<=4096')
        begin=time.perf_counter()
        self.reference=StereoDepth(calibration,disparities=disparities,block_size=block_size,max_depth=max_depth,
                                   lr_check=lr_check,fisheye_fov_degrees=fisheye_fov_degrees)
        r=self.reference
        self.c,self.K,self.R1,self.baseline,self.offset=calibration,r.K,r.R1,r.baseline,r.offset
        self.max_depth,self.lr_check,self.disparities=max_depth,lr_check,disparities
        self.placement=(rectify,matcher,geometry)
        self.paths,self.P1,self.P2,self.uniqueness=paths,P1,P2,uniqueness
        self.lr_tolerance,self.median=lr_tolerance,median
        self.map_points,self.full_cloud=map_points,full_cloud
        self.profile_kernels=False  # per-kernel CUDA events inside the matcher (adds event records)
        if matcher=='cuda-sgm':
            self.lr=(1.,-.5,float(lr_tolerance))  # right winner >=0 valid, |d-dR|<=tol
            sgm=f'cuda-census9x7-sgm{paths}p'
        else:
            self.lr=(-1.,float(-disparities),1.5)  # StereoDepth right matcher convention
            sgm='opencv-sgbm-cpu'
        stages=['cuda-remap' if rectify=='cuda' else 'opencv-remap-cpu',sgm,
                'cuda-mask-depth' if geometry=='cuda' else 'cpu-mask+native-depth-cpu']
        if full_cloud:stages.append('cuda-cloud')
        if map_points:stages.append(f'cuda-map-input{map_points}')
        self.backend='+'.join(stages)
        h,w=calibration.height,calibration.width
        self.shape=(h,w);n=h*w
        self.gpu=DriverModule(cubin)
        try:
            g=self.gpu
            self.buf={}
            def dev(name,nbytes):self.buf[name]=g.device(name,nbytes)
            for name,nbytes in [('raw_l',n),('raw_r',n),('rect_l',n),('rect_r',n),('census_l',8*n),('census_r',8*n),
                                ('cost',2*n*disparities),('d_l',4*n),('d_l2',4*n),('d_r',4*n),('roi_l',n),('roi_r',n),
                                ('mapx_l',4*n),('mapy_l',4*n),('mapx_r',4*n),('mapy_r',4*n),('depth',4*n),('valid',n),
                                ('counts',4*h),('offsets',4*h),('total',4),('points',12*n),('map',12*max(map_points,1))]:
                dev(name,nbytes)
            (mxl,myl),(mxr,myr)=r.maps
            for name,array in [('mapx_l',mxl),('mapy_l',myl),('mapx_r',mxr),('mapy_r',myr),
                               ('roi_l',r.roi[0].astype(np.uint8)),('roi_r',r.roi[1].astype(np.uint8))]:
                g.h2d(self.buf[name],np.ascontiguousarray(array))
            self.host={name:g.pinned(name,shape,dtype) for name,shape,dtype in [
                ('raw_l',(h,w),np.uint8),('raw_r',(h,w),np.uint8),('rect_l',(h,w),np.uint8),('rect_r',(h,w),np.uint8),
                ('d_l',(h,w),np.float32),('d_r',(h,w),np.float32),('depth',(h,w),np.float32),('valid',(h,w),np.uint8),
                ('total',(1,),np.int32),('points',(n,3),np.float32),('map',(max(map_points,1),3),np.float32)]}
            g.synchronize()
            self.info={'backend':self.backend,**g.info,
                       'device_buffer_bytes':sum(v[1] for v in g.device_buffers.values()),
                       'pinned_host_bytes':sum(a.nbytes for a in self.host.values()),
                       'initialization_ms':(time.perf_counter()-begin)*1000}
        except BaseException:
            self.gpu.close();raise
        self.last_timing_ms={}

    # -- individual device stages (inputs already on device) -----------------
    def _grid(self):
        h,w=self.shape;return ((w+31)//32,(h+7)//8,1),(32,8,1)

    def _remap(self):
        h,w=self.shape;grid,block=self._grid();i=C.c_int
        for side in 'lr':
            self.gpu.launch('remap_bilinear_u8',grid,block,self.buf['raw_'+side],i(w),i(h),self.buf['mapx_'+side],
                            self.buf['mapy_'+side],self.buf['rect_'+side],i(w),i(h))

    def _sgm(self):
        h,w=self.shape;D=self.disparities;grid,block=self._grid();i=C.c_int;g=self.gpu
        mark=(lambda name:g.record('k_'+name)) if self.profile_kernels else (lambda name:None)
        mark('start')
        g.launch('census9x7',grid,block,self.buf['rect_l'],self.buf['census_l'],i(w),i(h))
        g.launch('census9x7',grid,block,self.buf['rect_r'],self.buf['census_r'],i(w),i(h))
        mark('census')
        # The first path writes the aggregated volume, later paths accumulate
        # (each pixel is visited once per launch, so there are no races).
        for index,(dx,dy) in enumerate(SGM_DIRECTIONS[self.paths]):
            lines=h if dy==0 else (w if dx==0 else w+h-1)
            g.launch('sgm_path',((lines+3)//4,1,1),(32,4,1),self.buf['census_l'],self.buf['census_r'],self.buf['cost'],
                     i(w),i(h),i(D),i(dx),i(dy),i(self.P1),i(self.P2),i(lines),i(int(index>0)))
            mark(f'path{index}')
        target='d_l2' if self.median else 'd_l'
        g.launch('sgm_winner_left',grid,block,self.buf['cost'],self.buf[target],i(w),i(h),i(D),C.c_float(self.uniqueness))
        mark('winner_left')
        g.launch('sgm_winner_right',grid,block,self.buf['cost'],self.buf['d_r'],i(w),i(h),i(D))
        mark('winner_right')
        if self.median:g.launch('median3x3',grid,block,self.buf['d_l2'],self.buf['d_l'],i(w),i(h))
        mark('median')

    def kernel_breakdown(self):
        """Event times (ms) of the last SGM call; requires profile_kernels=True."""
        names=['start','census']+[f'path{i}' for i in range(self.paths)]+['winner_left','winner_right','median']
        return {b:self.gpu.elapsed('k_'+a,'k_'+b) for a,b in zip(names,names[1:])}

    def _validate(self):
        h,w=self.shape;grid,block=self._grid();i=C.c_int;f=C.c_float;sign,rmin,tol=self.lr
        self.gpu.launch('validate_depth',grid,block,self.buf['d_l'],self.buf['d_r'],self.buf['roi_l'],self.buf['roi_r'],
                        self.buf['depth'],self.buf['valid'],i(w),i(h),i(int(self.lr_check)),f(sign),f(rmin),f(tol),
                        f(self.K[0,0]),f(self.baseline),f(self.offset),f(self.max_depth))

    def _cloud(self):
        h,w=self.shape;i=C.c_int;d=C.c_double;g=self.gpu;K=self.K
        g.launch('row_count',(h,1,1),(256,1,1),self.buf['depth'],self.buf['counts'],i(w),i(h))
        g.launch('scan_rows',(1,1,1),(32,1,1),self.buf['counts'],self.buf['offsets'],i(h),self.buf['total'])
        g.launch('compact_cloud',(h,1,1),(256,1,1),self.buf['depth'],self.buf['offsets'],self.buf['points'],i(w),i(h),
                 d(K[0,0]),d(K[1,1]),d(K[0,2]),d(K[1,2]))
        if self.map_points:
            m=self.map_points
            g.launch('subsample_points',((m+127)//128,1,1),(128,1,1),self.buf['points'],self.buf['total'],self.buf['map'],i(m))

    def compute(self, frame):
        """Synchronous; timing_ms separates host->device, kernels (synchronized
        wall), device->host and CPU work. Every D2H is preceded by a sync so
        transfer time does not hide kernel time."""
        import cv2
        g=self.gpu;g.check_owner()
        if frame.calibration_hash!=self.c.digest or frame.left.shape!=self.shape:
            raise ValueError('Frame/calibration mismatch')
        rectify,matcher,geometry=self.placement;r=self.reference;H=self.host
        t={};tick=time.perf_counter;state={'last':tick()}
        def mark(name):
            now=tick();t[name]=t.get(name,0.)+(now-state['last'])*1000;state['last']=now
        begin=state['last']
        # 1. rectification
        if rectify=='cuda':
            np.copyto(H['raw_l'],frame.left);np.copyto(H['raw_r'],frame.right)
            g.h2d(self.buf['raw_l'],H['raw_l']);g.h2d(self.buf['raw_r'],H['raw_r']);mark('h2d_images')
            g.record('rect0');self._remap();g.record('rect1');g.synchronize();mark('rectify_kernel')
            g.d2h(H['rect_l'],self.buf['rect_l']);g.d2h(H['rect_r'],self.buf['rect_r'])
            left,right=H['rect_l'].copy(),H['rect_r'].copy();mark('d2h_rectified')
        else:
            left,right=[cv2.remap(im,*m,cv2.INTER_LINEAR) for im,m in zip((frame.left,frame.right),r.maps)]
            mark('rectify_cpu')
        rect_end=state['last']
        # 2. matching
        d_right=None
        if matcher=='cuda-sgm':
            if rectify=='cpu':
                np.copyto(H['rect_l'],left);np.copyto(H['rect_r'],right)
                g.h2d(self.buf['rect_l'],H['rect_l']);g.h2d(self.buf['rect_r'],H['rect_r']);mark('h2d_rectified')
            g.record('sgm0');self._sgm();g.record('sgm1');g.synchronize();mark('match_kernel')
            g.d2h(H['d_l'],self.buf['d_l']);disparity=H['d_l'].copy()
            if geometry=='cpu':g.d2h(H['d_r'],self.buf['d_r']);d_right=H['d_r'].copy()
            mark('d2h_disparity')
        else:
            disparity=r.left_matcher.compute(left,right).astype(np.float32)/16;mark('sgbm_left_cpu')
            d_right=r.right_matcher.compute(right,left).astype(np.float32)/16 if self.lr_check else np.zeros_like(disparity)
            mark('sgbm_right_cpu')
            if geometry=='cuda':
                np.copyto(H['d_l'],disparity);np.copyto(H['d_r'],d_right)
                g.h2d(self.buf['d_l'],H['d_l']);g.h2d(self.buf['d_r'],H['d_r']);mark('h2d_disparity')
        stereo_end=state['last']
        # 3. masks + depth (+ cloud/map input)
        points=map_points=None
        if geometry=='cuda':
            g.record('geo0');self._validate()
            if self.full_cloud or self.map_points:self._cloud()
            g.record('geo1');g.synchronize();mark('geometry_kernel')
            g.d2h(H['depth'],self.buf['depth']);g.d2h(H['valid'],self.buf['valid'])
            z=H['depth'].copy();valid=H['valid'].astype(bool)
            if self.full_cloud or self.map_points:
                g.d2h(H['total'],self.buf['total']);count=int(H['total'][0])
                if self.full_cloud:
                    view=H['points'][:count];g.d2h(view,self.buf['points']);points=view.copy()
                if self.map_points:
                    m=min(count,self.map_points);view=H['map'][:m]
                    if m:g.d2h(view,self.buf['map'])
                    map_points=view.copy()
            mark('d2h_outputs')
        else:
            sign,rmin,tol=self.lr
            z,valid=validate_depth_cpu(disparity,d_right,r.roi[0],r.roi[1],self.lr_check,sign,rmin,tol,
                                       self.K[0,0],self.baseline,self.offset,self.max_depth)
            mark('mask_depth_cpu')
        end=state['last']
        t.update(rectify=(rect_end-begin)*1000,stereo=(stereo_end-rect_end)*1000,depth=(end-stereo_end)*1000,
                 total=(end-begin)*1000)
        for name,(a,b,used) in {'rectify_event':('rect0','rect1',rectify=='cuda'),
                                'match_event':('sgm0','sgm1',matcher=='cuda-sgm'),
                                'geometry_event':('geo0','geo1',geometry=='cuda')}.items():
            if used:t[name]=g.elapsed(a,b)
        self.last_timing_ms=t
        return CudaDepthResult(left,right,disparity,z,valid,self.K,self.R1,self.baseline,self.backend,
                               {k:t[k] for k in ('rectify','stereo','depth')},points=points,map_points=map_points,
                               map_points_limit=self.map_points,gpu_timing_ms=dict(t))

    def compute_map_input(self, frame, with_depth=False):
        """Device-resident hot path: one H2D of raw L/R, rectify -> SGM ->
        mask/Z -> ordered cloud -> map-input selection on the device, a single
        synchronization, then D2H of only the selected points (and Z/valid when
        with_depth). Returns a MapInput; no rectified images or disparity are
        downloaded. Requires the all-CUDA placement with map_points > 0."""
        g=self.gpu;g.check_owner()
        if self.placement!=('cuda','cuda-sgm','cuda') or not self.map_points:
            raise RuntimeError('Hot path requires rectify=cuda, matcher=cuda-sgm, geometry=cuda and map_points>0')
        if frame.calibration_hash!=self.c.digest or frame.left.shape!=self.shape:
            raise ValueError('Frame/calibration mismatch')
        H=self.host;tick=time.perf_counter;t={}
        begin=tick()
        np.copyto(H['raw_l'],frame.left);np.copyto(H['raw_r'],frame.right)
        g.record('hot0')
        g.h2d(self.buf['raw_l'],H['raw_l']);g.h2d(self.buf['raw_r'],H['raw_r'])
        g.record('hot1');self._remap();g.record('hot2');self._sgm();g.record('hot3')
        self._validate();self._cloud();g.record('hot4')
        submitted=tick();t['host_submit']=(submitted-begin)*1000
        g.synchronize();synced=tick();t['wait_device']=(synced-submitted)*1000
        g.d2h(H['total'],self.buf['total']);count=int(H['total'][0])
        m=min(count,self.map_points);view=H['map'][:m]
        if m:g.d2h(view,self.buf['map'])
        points=view.copy();depth=valid=None
        if with_depth:
            g.d2h(H['depth'],self.buf['depth']);g.d2h(H['valid'],self.buf['valid'])
            depth=H['depth'].copy();valid=H['valid'].astype(bool)
        end=tick();t['d2h_outputs']=(end-synced)*1000;t['total']=(end-begin)*1000
        for name,(a,b) in {'h2d_images_event':('hot0','hot1'),'rectify_event':('hot1','hot2'),
                           'match_event':('hot2','hot3'),'geometry_event':('hot3','hot4')}.items():
            t[name]=g.elapsed(a,b)
        self.last_timing_ms=t
        return MapInput(points,count,depth,valid,self.K,self.R1,self.backend+'+hot-path',dict(t),self.map_points)

    def close(self):self.gpu.close()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()


class CudaMapInputMapper(OctomapMapper):
    """OctomapMapper whose input selection is the GPU subsample; no CPU fallback."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args,**kwargs);self.backend='octomap-cpu+cuda-map-input'

    def select_points(self, depth):
        if getattr(depth,'map_points',None) is None or depth.map_points_limit!=self.max_points:
            raise RuntimeError('Depth result has no GPU map input for this max_points')
        return depth.map_points

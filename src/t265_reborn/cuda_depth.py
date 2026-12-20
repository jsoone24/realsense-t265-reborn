"""Optional, explicit CUDA Driver API geometry stage. No automatic CPU fallback.

Supply machine code compiled for the device (Nano: sm_53 cubin); this does not
require a newer libcudart on the legacy Nano. One instance owns a CUDA context,
two bounded buffers, and must be used/closed on its creating thread.
"""
import ctypes as C
import hashlib
import math
from pathlib import Path
import threading
import time
import numpy as np


class CudaDepth:
    backend='cuda-driver-depth'

    def __init__(self, cubin, max_pixels=848*800):
        if not 1<=max_pixels<=848*800:raise ValueError('GPU geometry buffer limit is 848x800')
        begin=time.perf_counter()
        self.owner=threading.get_ident();self.max_pixels=max_pixels
        self.context=C.c_void_p();self.module=C.c_void_p()
        self.input=C.c_uint64();self.output=C.c_uint64();self.closed=False
        self.last_timing_ms={}
        self.driver=C.CDLL('libcuda.so.1')
        signatures={
            'cuInit':[C.c_uint], 'cuDriverGetVersion':[C.POINTER(C.c_int)],
            'cuDeviceGet':[C.POINTER(C.c_int),C.c_int],
            'cuDeviceGetName':[C.c_char_p,C.c_int,C.c_int],
            'cuDeviceGetAttribute':[C.POINTER(C.c_int),C.c_int,C.c_int],
            'cuCtxCreate_v2':[C.POINTER(C.c_void_p),C.c_uint,C.c_int],
            'cuCtxDestroy_v2':[C.c_void_p], 'cuCtxSynchronize':[],
            'cuModuleLoad':[C.POINTER(C.c_void_p),C.c_char_p],
            'cuModuleUnload':[C.c_void_p],
            'cuModuleGetFunction':[C.POINTER(C.c_void_p),C.c_void_p,C.c_char_p],
            'cuMemAlloc_v2':[C.POINTER(C.c_uint64),C.c_size_t],
            'cuMemFree_v2':[C.c_uint64],
            'cuMemcpyHtoD_v2':[C.c_uint64,C.c_void_p,C.c_size_t],
            'cuMemcpyDtoH_v2':[C.c_void_p,C.c_uint64,C.c_size_t],
            'cuLaunchKernel':[C.c_void_p]+[C.c_uint]*7+[C.c_void_p,C.POINTER(C.c_void_p),C.c_void_p],
        }
        for name,args in signatures.items():
            function=getattr(self.driver,name);function.argtypes=args;function.restype=C.c_int
        try:
            path=Path(cubin).resolve(strict=True)
            if path.stat().st_size>1024*1024:raise ValueError('Geometry cubin exceeds 1MiB')
            self.call('cuInit',0)
            version=C.c_int();device=C.c_int();major=C.c_int();minor=C.c_int()
            self.call('cuDriverGetVersion',C.byref(version));self.call('cuDeviceGet',C.byref(device),0)
            name=C.create_string_buffer(128);self.call('cuDeviceGetName',name,len(name),device)
            self.call('cuDeviceGetAttribute',C.byref(major),75,device)
            self.call('cuDeviceGetAttribute',C.byref(minor),76,device)
            self.call('cuCtxCreate_v2',C.byref(self.context),0,device)
            self.call('cuModuleLoad',C.byref(self.module),str(path).encode())
            self.kernel=C.c_void_p();self.call('cuModuleGetFunction',C.byref(self.kernel),self.module,b'disparity_to_depth')
            self.call('cuMemAlloc_v2',C.byref(self.input),4*max_pixels)
            self.call('cuMemAlloc_v2',C.byref(self.output),4*max_pixels)
            self.info={'backend':self.backend,'device':name.value.decode(),'driver_api':version.value,
                'compute_capability':[major.value,minor.value],'device_buffer_bytes':8*max_pixels,
                'cubin_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'initialization_ms':(time.perf_counter()-begin)*1000}
        except BaseException:
            self.close();raise

    def call(self, name, *args):
        code=getattr(self.driver,name)(*args)
        if code:raise RuntimeError(f'{name} failed with CUDA Driver API error {code}')

    def __call__(self, disparity, fx, baseline, offset, max_depth):
        if self.closed or threading.get_ident()!=self.owner:
            raise RuntimeError('CUDA geometry context is closed or used by another thread')
        if not all(math.isfinite(x) for x in (fx,baseline,offset,max_depth)) or min(fx,baseline,max_depth)<=0:
            raise ValueError('Finite geometry and positive fx/baseline/range required')
        begin=time.perf_counter()
        values=np.ascontiguousarray(disparity,dtype=np.float32)
        if values.ndim!=2 or not 0<values.size<=self.max_pixels:raise ValueError('Invalid bounded disparity shape')
        result=np.empty_like(values)
        self.call('cuMemcpyHtoD_v2',self.input,values.ctypes.data,values.nbytes)
        copied=time.perf_counter()
        parameters=[self.input,self.output,C.c_int(values.size),C.c_float(fx),C.c_float(baseline),C.c_float(offset),C.c_float(max_depth)]
        arguments=(C.c_void_p*len(parameters))(*[C.cast(C.byref(p),C.c_void_p) for p in parameters])
        self.call('cuLaunchKernel',self.kernel,(values.size+255)//256,1,1,256,1,1,0,None,arguments,None)
        self.call('cuCtxSynchronize')
        computed=time.perf_counter()
        self.call('cuMemcpyDtoH_v2',result.ctypes.data,self.output,result.nbytes)
        end=time.perf_counter()
        self.last_timing_ms={'prepare_h2d':(copied-begin)*1000,'launch_sync':(computed-copied)*1000,
                            'd2h':(end-computed)*1000,'total':(end-begin)*1000}
        return result

    def close(self):
        if self.closed:return
        if threading.get_ident()!=self.owner:raise RuntimeError('Close CUDA context on its creating thread')
        errors=[]
        for name,value in [('cuMemFree_v2',self.output),('cuMemFree_v2',self.input),
                           ('cuModuleUnload',self.module),('cuCtxDestroy_v2',self.context)]:
            if value.value:
                code=getattr(self.driver,name)(value)
                if code:errors.append(f'{name}: {code}')
        self.closed=True
        if errors:raise RuntimeError('CUDA cleanup failed: '+', '.join(errors))

    def __enter__(self):return self
    def __exit__(self,*_):self.close()

// Optional CUDA stereo stages loaded through the CUDA Driver API (no libcudart).
// Compiled to device machine code (sm_53 Nano, sm_86 RTX3070); see
// scripts/build_cuda_stereo.sh. Every kernel has a CPU reference test in
// tests/test_cuda_stereo.py. No kernel here silently replaces a CPU stage.
#include <stdint.h>
#include <math.h>

#define FULL_MASK 0xffffffffu
#define SGM_MAX_GROUPS 4          // disparities <= 128
#define SGM_INF 0x3fff
#define CENSUS_INVALID_COST 64    // > maximum 9x7 census Hamming distance (62)

// ---------------------------------------------------------------------------
// (a) Rectification: bilinear remap emulating OpenCV 4.x cv::remap with
// CV_32FC1 maps, INTER_LINEAR and BORDER_CONSTANT(0): coordinates are rounded
// to 1/32 pixel (round-half-even), weights are 15-bit fixed point and the sum
// is rounded with +2^14 >> 15.
extern "C" __global__ void remap_bilinear_u8(const uint8_t* __restrict__ src, int sw, int sh,
        const float* __restrict__ mapx, const float* __restrict__ mapy,
        uint8_t* __restrict__ dst, int dw, int dh) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=dw||y>=dh)return;
    int i=y*dw+x;
    float fx=mapx[i]*32.f, fy=mapy[i]*32.f;
    // x86 cvRound/v_round: round half to even; NaN/overflow become INT_MIN,
    // which saturates to a fully outside coordinate (constant border).
    if(!(fabsf(fx)<2147483520.f)||!(fabsf(fy)<2147483520.f)){dst[i]=0;return;}
    int X=__float2int_rn(fx), Y=__float2int_rn(fy);
    int sx=X>>5, sy=Y>>5;
    sx=sx>32767?32767:(sx<-32768?-32768:sx);
    sy=sy>32767?32767:(sy<-32768?-32768:sy);
    int ax=X&31, ay=Y&31;
    if(sx>=sw||sx+1<0||sy>=sh||sy+1<0){dst[i]=0;return;}
    int w0=(32-ax)*(32-ay)*32, w1=ax*(32-ay)*32, w2=(32-ax)*ay*32, w3=ax*ay*32;
    bool x0=sx>=0&&sx<sw, x1=sx+1>=0&&sx+1<sw, y0=sy>=0&&sy<sh, y1=sy+1>=0&&sy+1<sh;
    int v0=(x0&&y0)?src[sy*sw+sx]:0, v1=(x1&&y0)?src[sy*sw+sx+1]:0;
    int v2=(x0&&y1)?src[(sy+1)*sw+sx]:0, v3=(x1&&y1)?src[(sy+1)*sw+sx+1]:0;
    int value=(v0*w0+v1*w1+v2*w2+v3*w3+(1<<14))>>15;
    dst[i]=(uint8_t)(value<0?0:(value>255?255:value));
}

// ---------------------------------------------------------------------------
// (b) Census-cost semi-global matching. 9x7 census (62 bits, clamp-to-edge),
// Hamming cost computed on the fly, path aggregation with P1/P2, one warp per
// scanline, lane handles disparities d = 32*k + lane.
extern "C" __global__ void census9x7(const uint8_t* __restrict__ img, unsigned long long* __restrict__ out,
                                     int w, int h) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=w||y>=h)return;
    int c=img[y*w+x];
    unsigned long long bits=0;
    for(int dy=-3;dy<=3;++dy){
        int yy=min(max(y+dy,0),h-1);
        for(int dx=-4;dx<=4;++dx){
            if(dx==0&&dy==0)continue;
            int xx=min(max(x+dx,0),w-1);
            bits=(bits<<1)|(unsigned long long)(img[yy*w+xx]<c);
        }
    }
    out[y*w+x]=bits;
}

__device__ __forceinline__ int warp_min(int v){
    for(int o=16;o>0;o>>=1)v=min(v,__shfl_xor_sync(FULL_MASK,v,o));
    return v;
}

extern "C" __global__ void sgm_path(const unsigned long long* __restrict__ cl,
        const unsigned long long* __restrict__ cr, uint16_t* __restrict__ S,
        int w, int h, int D, int dx, int dy, int P1, int P2, int lines, int accumulate) {
    int lane=threadIdx.x;
    int line=blockIdx.x*blockDim.y+threadIdx.y;
    if(line>=lines)return;  // whole warp exits together
    int x,y;
    if(dy==0){x=dx>0?0:w-1;y=line;}
    else if(dx==0){x=line;y=dy>0?0:h-1;}
    else if(line<w){x=line;y=dy>0?0:h-1;}
    else{int j=line-w+1;x=dx>0?0:w-1;y=dy>0?j:h-1-j;}
    int groups=(D+31)>>5;
    int prev[SGM_MAX_GROUPS];
    int prev_min=0;
    bool first=true;
    while(x>=0&&x<w&&y>=0&&y<h){
        int p=y*w+x;
        unsigned long long left=cl[p];
        int cur[SGM_MAX_GROUPS];
        int local=SGM_INF;
        #pragma unroll
        for(int k=0;k<SGM_MAX_GROUPS;++k){
            if(k<groups){
            int d=32*k+lane;
            int cost=SGM_INF;
            if(d<D)cost=(x-d>=0)?__popcll(left^cr[p-d]):CENSUS_INVALID_COST;
            if(first){cur[k]=cost;}
            else{
                int lower=__shfl_up_sync(FULL_MASK,prev[k],1);
                int wrap_lower=(k>0)?__shfl_sync(FULL_MASK,prev[k>0?k-1:0],31):SGM_INF;
                if(lane==0)lower=wrap_lower;
                int upper=__shfl_down_sync(FULL_MASK,prev[k],1);
                int wrap_upper=(k+1<groups)?__shfl_sync(FULL_MASK,prev[k+1<groups?k+1:k],0):SGM_INF;
                if(lane==31)upper=wrap_upper;
                int best=min(prev[k],min(min(lower,upper)+P1,prev_min+P2));
                cur[k]=(d<D)?cost+best-prev_min:SGM_INF;
            }
            if(d<D){
                local=min(local,cur[k]);
                uint16_t* target=S+(size_t)p*D+d;
                *target=(uint16_t)(accumulate?*target+cur[k]:cur[k]);
            }
            }
        }
        prev_min=warp_min(local);
        #pragma unroll
        for(int k=0;k<SGM_MAX_GROUPS;++k)if(k<groups)prev[k]=cur[k];
        first=false;x+=dx;y+=dy;
    }
}

// Left winner-take-all with uniqueness (second best outside d+-1) and
// parabola subpixel. Invalid = -1.
extern "C" __global__ void sgm_winner_left(const uint16_t* __restrict__ S, float* __restrict__ disparity,
        int w, int h, int D, float uniqueness) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=w||y>=h)return;
    const uint16_t* s=S+(size_t)(y*w+x)*D;
    int best=1<<30,bd=0;
    for(int d=0;d<D;++d){int v=s[d];if(v<best){best=v;bd=d;}}
    int second=1<<30;
    for(int d=0;d<D;++d)if(d<bd-1||d>bd+1)second=min(second,(int)s[d]);
    float out=-1.f;
    if(bd<=x&&(float)best<=uniqueness*(float)second){
        out=(float)bd;
        if(bd>0&&bd<D-1){
            float a=s[bd-1],b=s[bd],c=s[bd+1];
            float den=a-2.f*b+c;
            if(den>0.f)out+=(a-c)/(2.f*den);
        }
    }
    disparity[y*w+x]=out;
}

// Right-image disparity from the same aggregated volume: S_R(xr,d)=S_L(xr+d,d).
extern "C" __global__ void sgm_winner_right(const uint16_t* __restrict__ S, float* __restrict__ disparity,
        int w, int h, int D) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=w||y>=h)return;
    int best=1<<30,bd=-1;
    for(int d=0;d<D&&x+d<w;++d){int v=S[(size_t)(y*w+x+d)*D+d];if(v<best){best=v;bd=d;}}
    disparity[y*w+x]=(float)bd;
}

// 3x3 median of the left disparity (invalid -1 participates, as in libSGM).
extern "C" __global__ void median3x3(const float* __restrict__ in, float* __restrict__ out, int w, int h) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=w||y>=h)return;
    if(x==0||y==0||x==w-1||y==h-1){out[y*w+x]=in[y*w+x];return;}
    float v[9];int n=0;
    for(int j=-1;j<=1;++j)for(int i=-1;i<=1;++i)v[n++]=in[(y+j)*w+x+i];
    for(int i=1;i<9;++i){float t=v[i];int j=i-1;while(j>=0&&v[j]>t){v[j+1]=v[j];--j;}v[j+1]=t;}
    out[y*w+x]=v[4];
}

// ---------------------------------------------------------------------------
// (c) Validity masks + disparity->Z. Same semantics as StereoDepth.compute:
// d>0, left ROI, xr=rint(x-d) inside, right ROI at xr, optional LR check
// (r=sign*right[xr], valid when right[xr]>right_min and |d-r|<=tolerance),
// then Z=(fx*baseline)/(d-offset) finite, positive and <= max_depth.
extern "C" __global__ void validate_depth(const float* __restrict__ d_left, const float* __restrict__ d_right,
        const uint8_t* __restrict__ roi_left, const uint8_t* __restrict__ roi_right,
        float* __restrict__ depth, uint8_t* __restrict__ valid, int w, int h,
        int lr_check, float right_sign, float right_min, float tolerance,
        float fx, float baseline, float offset, float max_depth) {
    int x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=w||y>=h)return;
    int i=y*w+x;
    float d=d_left[i];
    bool ok=(d>0.f)&&roi_left[i];
    int xr=(int)rintf((float)x-d);
    bool inside=xr>=0&&xr<w;
    int xc=min(max(xr,0),w-1);
    ok=ok&&inside&&roi_right[y*w+xc];
    if(lr_check){
        float r=d_right[y*w+xc];
        ok=ok&&(r>right_min)&&(fabsf(d-right_sign*r)<=tolerance);
    }
    float corrected=d-offset;
    float z=(fx*baseline)/corrected;
    bool zok=isfinite(corrected)&&corrected>0.f&&isfinite(z)&&z<=max_depth;
    ok=ok&&zok;
    depth[i]=ok?z:nanf("");
    valid[i]=ok?1:0;
}

// ---------------------------------------------------------------------------
// (c) Ordered point cloud (row-major order identical to geometry.cloud) and
// (d) map-input selection identical to OctomapMapper (np.linspace indices).
extern "C" __global__ void row_count(const float* __restrict__ depth, int* __restrict__ counts, int w, int h) {
    __shared__ int partial[32];
    int y=blockIdx.x, n=0;
    for(int x=threadIdx.x;x<w;x+=blockDim.x){float z=depth[y*w+x];n+=(isfinite(z)&&z>0.f);}
    for(int o=16;o>0;o>>=1)n+=__shfl_xor_sync(FULL_MASK,n,o);
    if((threadIdx.x&31)==0)partial[threadIdx.x>>5]=n;
    __syncthreads();
    if(threadIdx.x==0){int s=0;for(int i=0;i<(int)(blockDim.x>>5);++i)s+=partial[i];counts[y]=s;}
}

extern "C" __global__ void scan_rows(const int* __restrict__ counts, int* __restrict__ offsets, int h, int* __restrict__ total) {
    if(threadIdx.x!=0||blockIdx.x!=0)return;
    int s=0;
    for(int y=0;y<h;++y){offsets[y]=s;s+=counts[y];}
    *total=s;
}

extern "C" __global__ void compact_cloud(const float* __restrict__ depth, const int* __restrict__ offsets,
        float* __restrict__ points, int w, int h, double fx, double fy, double cx, double cy) {
    __shared__ int warp_totals[32];
    __shared__ int base;
    int y=blockIdx.x;
    int lane=threadIdx.x&31, warp=threadIdx.x>>5, warps=blockDim.x>>5;
    if(threadIdx.x==0)base=offsets[y];
    __syncthreads();
    for(int start=0;start<w;start+=blockDim.x){
        int x=start+threadIdx.x;
        float z=x<w?depth[y*w+x]:0.f;
        bool ok=x<w&&isfinite(z)&&z>0.f;
        unsigned ballot=__ballot_sync(FULL_MASK,ok);
        int before=__popc(ballot&((1u<<lane)-1u));
        if(lane==0)warp_totals[warp]=__popc(ballot);
        __syncthreads();
        int prefix=0,chunk=0;
        for(int i=0;i<warps;++i){if(i<warp)prefix+=warp_totals[i];chunk+=warp_totals[i];}
        if(ok){
            int o=base+prefix+before;
            double zd=(double)z;
            points[3*o]=(float)(__ddiv_rn(__dmul_rn(__dsub_rn((double)x,cx),zd),fx));
            points[3*o+1]=(float)(__ddiv_rn(__dmul_rn(__dsub_rn((double)y,cy),zd),fy));
            points[3*o+2]=z;
        }
        __syncthreads();
        if(threadIdx.x==0)base+=chunk;
        __syncthreads();
    }
}

extern "C" __global__ void subsample_points(const float* __restrict__ points, const int* __restrict__ total,
        float* __restrict__ out, int limit) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=limit)return;
    int n=*total;
    int index;
    if(n<=limit){if(i>=n)return;index=i;}
    else if(i==limit-1){index=n-1;}
    else{double step=__ddiv_rn((double)(n-1),(double)(limit-1));index=(int)__dmul_rn((double)i,step);}
    out[3*i]=points[3*index];out[3*i+1]=points[3*index+1];out[3*i+2]=points[3*index+2];
}

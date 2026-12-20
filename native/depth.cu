// Optional geometry stage only. Stereo matching and map integration remain on CPU.
#include <math.h>
extern "C" __global__ void disparity_to_depth(const float* disparity, float* depth,
                                             int count, float fx, float baseline,
                                             float offset, float max_depth) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=count)return;
    float corrected=disparity[i]-offset;
    float z=(fx*baseline)/corrected;
    depth[i]=(isfinite(corrected) && corrected>0 && isfinite(z) && z<=max_depth)
        ? z : nanf("");
}

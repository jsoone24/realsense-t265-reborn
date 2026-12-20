#include <t265_reborn/geometry.hpp>
#include <iostream>
int main() {
    using namespace t265_reborn;
    // Different rectified principal points are accounted for: d=8, offset=2.
    float z=depth_from_disparity(8,120,.1,2,10);
    auto p=deproject(70,40,z,{120,120,64,48});
    auto uv=project(p,{120,120,64,48});
    if(std::abs(z-2)>1e-6 || std::abs(uv[0]-70)>1e-6 || std::abs(uv[1]-40)>1e-6) return 1;
    if(std::isfinite(depth_from_disparity(2,120,.1,2,10)))return 2;
    std::cout << "geometry PASS: corrected disparity, depth, projection roundtrip\n";
}

#pragma once
#include <array>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace t265_reborn {
// Rectified optical coordinates: +X right, +Y down, +Z forward; metres.
struct Camera { double fx, fy, cx, cy; };
using Point = std::array<double, 3>;
using Transform = std::array<double, 16>; // row-major T_destination_source
inline float depth_from_disparity(float disparity, double fx, double baseline,
                                 double cx_left_minus_right, double max_depth) {
    if (!(fx > 0 && baseline > 0 && max_depth > 0))
        throw std::invalid_argument("Positive fx, baseline and max_depth required");
    const double corrected = disparity - cx_left_minus_right;
    const double z = fx * baseline / corrected;
    return std::isfinite(corrected) && corrected > 0 && std::isfinite(z) && z <= max_depth
        ? static_cast<float>(z) : std::numeric_limits<float>::quiet_NaN();
}
inline Point deproject(double u, double v, double z, const Camera& k) {
    if (!(k.fx > 0 && k.fy > 0 && std::isfinite(z) && z > 0))
        throw std::invalid_argument("Invalid deprojection geometry");
    return {(u-k.cx)*z/k.fx, (v-k.cy)*z/k.fy, z};
}
inline Point transform_point(const Point& p, const Transform& t) {
    return {t[0]*p[0]+t[1]*p[1]+t[2]*p[2]+t[3],
            t[4]*p[0]+t[5]*p[1]+t[6]*p[2]+t[7],
            t[8]*p[0]+t[9]*p[1]+t[10]*p[2]+t[11]};
}
inline std::array<double,2> project(const Point& p, const Camera& k) {
    if (!(p[2] > 0)) throw std::invalid_argument("Point behind camera");
    return {k.fx*p[0]/p[2]+k.cx,k.fy*p[1]/p[2]+k.cy};
}
}

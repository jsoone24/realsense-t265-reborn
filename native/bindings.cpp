#include <t265_reborn/geometry.hpp>
#include <pybind11/pybind11.h>
#include <pybind11/numpy.h>
#include <pybind11/stl.h>
#ifdef REBORN_HAVE_OCTOMAP
#include <octomap/OcTree.h>
#endif
namespace py = pybind11;
using namespace t265_reborn;
using FloatArray = py::array_t<float,py::array::c_style | py::array::forcecast>;
#ifdef REBORN_HAVE_OCTOMAP
class LocalMap {
    octomap::OcTree tree;
    size_t max_nodes;
    unsigned resets=0;
public:
    LocalMap(double resolution,size_t capacity):tree(resolution),max_nodes(capacity) {
        if (!(std::isfinite(resolution) && resolution>=.01 && resolution<=1 && capacity>=100 && capacity<=2000000))
            throw std::invalid_argument("Map limits: resolution .01..1m, nodes 100..2000000");
    }
    py::dict integrate(FloatArray points, std::array<float,3> origin, double max_range) {
        auto a=points.unchecked<2>();
        if(a.shape(1)!=3 || a.shape(0)>4096 || !(std::isfinite(max_range) && max_range>0 && max_range<=50))
            throw std::invalid_argument("Map requires <=4096 Nx3 points and range 0..50m");
        for(auto x:origin) if(!std::isfinite(x)) throw std::invalid_argument("Invalid origin");
        octomap::Pointcloud cloud;
        for(py::ssize_t i=0;i<a.shape(0);++i) {
            if(!std::isfinite(a(i,0)) || !std::isfinite(a(i,1)) || !std::isfinite(a(i,2))) continue;
            double range=0;
            for(int j=0;j<3;++j) range+=std::pow(a(i,j)-origin[j],2);
            if(range<=max_range*max_range) cloud.push_back(a(i,0),a(i,1),a(i,2));
        }
        bool reset=false;
        {
            py::gil_scoped_release release;
            // Standard OctoMap probabilistic ray insertion; no new mapping engine.
            tree.insertPointCloud(cloud,octomap::point3d(origin[0],origin[1],origin[2]),max_range,false,true);
            if(tree.size()>max_nodes) {tree.clear(); ++resets; reset=true;}
        }
        py::dict out;
        out["nodes"]=tree.size();out["memory_bytes"]=tree.memoryUsage();out["resets"]=resets;
        out["reset_this_frame"]=reset;out["input_points"]=cloud.size();out["backend"]="octomap-cpu";
        return out;
    }
    FloatArray occupied(size_t limit) const {
        if(limit>100000) throw std::invalid_argument("Export capped at 100000 cells");
        std::vector<std::array<float,3>> pts;
        for(auto it=tree.begin_leafs();it!=tree.end_leafs() && pts.size()<limit;++it)
            if(tree.isNodeOccupied(*it))pts.push_back({float(it.getX()),float(it.getY()),float(it.getZ())});
        FloatArray out({static_cast<py::ssize_t>(pts.size()),py::ssize_t(3)});
        auto a=out.mutable_unchecked<2>();
        for(size_t i=0;i<pts.size();++i)for(int j=0;j<3;++j)a(i,j)=pts[i][j];
        return out;
    }
};
#endif
PYBIND11_MODULE(_native,m) {
    m.attr("__version__")="0.1.0";
    m.def("depth_from_disparity",[](FloatArray disparity,double fx,double baseline,double offset,double max_depth) {
        auto d=disparity.unchecked<2>();
        FloatArray out({d.shape(0),d.shape(1)});auto z=out.mutable_unchecked<2>();
        py::gil_scoped_release release;
        for(py::ssize_t y=0;y<d.shape(0);++y)for(py::ssize_t x=0;x<d.shape(1);++x)
            z(y,x)=depth_from_disparity(d(y,x),fx,baseline,offset,max_depth);
        return out;
    });
#ifdef REBORN_HAVE_OCTOMAP
    py::class_<LocalMap>(m,"LocalMap").def(py::init<double,size_t>())
      .def("integrate",&LocalMap::integrate).def("occupied",&LocalMap::occupied,py::arg("limit")=20000);
#endif
}

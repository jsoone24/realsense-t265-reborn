// Small ARM64 CPU portability/measurement path using the public geometry API.
#include <t265_reborn/geometry.hpp>
#include <opencv2/opencv.hpp>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <vector>
int main(int argc,char** argv) try {
    if(argc!=4)return 2;
    int frames=std::stoi(argv[2]),nd=std::stoi(argv[3]);
    if(frames<1 || frames>60 || (nd!=16 && nd!=32))return 2;
    cv::setNumThreads(1);
    auto matcher=[&](int minimum){return cv::StereoSGBM::create(minimum,nd,5,200,800,1,31,10,50,2,cv::StereoSGBM::MODE_SGBM);};
    auto left=matcher(0),right=matcher(1-nd);
    std::vector<double> times,depths,errors;long valid=0,total=0;
    for(int i=0;i<frames;++i) {
        std::ostringstream stem;stem<<argv[1]<<'/'<<std::setfill('0')<<std::setw(6)<<i;
        auto l=cv::imread(stem.str()+"-left.pgm",cv::IMREAD_GRAYSCALE);
        auto r=cv::imread(stem.str()+"-right.pgm",cv::IMREAD_GRAYSCALE);
        if(l.empty()||r.empty()||l.size()!=r.size()||l.cols!=192||l.rows!=128)return 3;
        auto begin=std::chrono::steady_clock::now();cv::Mat dl,dr;
        left->compute(l,r,dl);right->compute(r,l,dr);
        for(int y=0;y<l.rows;++y)for(int x=0;x<l.cols;++x) {
            float disparity=dl.at<short>(y,x)/16.f;int xr=std::lrint(x-disparity);
            ++total;
            if(disparity<=0||xr<0||xr>=l.cols)continue;
            float rd=dr.at<short>(y,xr)/16.f;
            if(rd<=-nd||std::abs(disparity+rd)>1.5)continue;
            float z=t265_reborn::depth_from_disparity(disparity,160,.1,0,8);
            if(std::isfinite(z)){++valid;depths.push_back(z);errors.push_back(std::abs(z-2.));}
        }
        times.push_back(std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-begin).count());
    }
    if(depths.empty())return 4;
    std::sort(times.begin(),times.end());std::sort(depths.begin(),depths.end());std::sort(errors.begin(),errors.end());
    double median=times[times.size()/2],p95=times[std::min(times.size()-1,size_t(std::ceil(times.size()*.95)-1))];
    std::cout<<std::setprecision(10)<<"{\"backend\":\"opencv-sgbm-cpu/cpp-geometry-cpu\",\"opencv\":\""<<CV_VERSION
      <<"\",\"frames\":"<<frames<<",\"disparities\":"<<nd<<",\"median_ms\":"<<median<<",\"p95_ms\":"<<p95
      <<",\"valid_fraction\":"<<double(valid)/total<<",\"depth_median_m\":"<<depths[depths.size()/2]
      <<",\"depth_error_p95_m\":"<<errors[size_t((errors.size()-1)*.95)]<<"}\n";
    return std::abs(depths[depths.size()/2]-2)<.03 && double(valid)/total>.4 ? 0:5;
} catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}

// Synthetic SDK recorder regression, independent of a camera and its firmware.
#include <librealsense2/rs.hpp>
#include <librealsense2/hpp/rs_internal.hpp>
#include <atomic>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <thread>
#include <vector>
#include <cmath>

int main(int argc, char** argv) try {
    if (argc != 2) return 2;
    const std::string file = argv[1];
    if (std::filesystem::exists(file)) std::filesystem::remove(file);
    constexpr int width=64, height=48, frames=12;
    {
        rs2::software_device device;
        device.register_info(RS2_CAMERA_INFO_NAME,"Synthetic T265 recording regression");
        auto sensor = device.add_sensor("Synthetic tracking");
        rs2_intrinsics k{width,height,32,24,50,50,RS2_DISTORTION_KANNALA_BRANDT4,{0,0,0,0,0}};
        auto left = sensor.add_video_stream({RS2_STREAM_FISHEYE,1,1,width,height,30,1,RS2_FORMAT_Y8,k});
        auto right = sensor.add_video_stream({RS2_STREAM_FISHEYE,2,2,width,height,30,1,RS2_FORMAT_Y8,k});
        auto pose = sensor.add_pose_stream({RS2_STREAM_POSE,0,3,30,RS2_FORMAT_6DOF});
        left.register_extrinsics_to(right,{{1,0,0,0,1,0,0,0,1},{-0.064f,0,0}});
        left.register_extrinsics_to(pose,{{1,0,0,0,-1,0,0,0,-1},{0.032f,0,0}});
        auto gyro = sensor.add_motion_stream({RS2_STREAM_GYRO,0,4,30,RS2_FORMAT_MOTION_XYZ32F,{}});
        auto accel = sensor.add_motion_stream({RS2_STREAM_ACCEL,0,5,30,RS2_FORMAT_MOTION_XYZ32F,{}});
        left.register_extrinsics_to(gyro,{{1,0,0,0,1,0,0,0,1},{0,0,0}});
        left.register_extrinsics_to(accel,{{1,0,0,0,1,0,0,0,1},{0,0,0}});
        auto record = rs2::recorder(file,device,false);
        auto recording_sensor = record.query_sensors().at(0);
        recording_sensor.open({left,right,pose,gyro,accel});
        recording_sensor.start([](rs2::frame){});
        for (int i=1;i<=frames;++i) {
            for (auto profile : {left,right}) {
                auto pixels = new uint8_t[width*height];
                std::fill(pixels,pixels+width*height,uint8_t(i+profile.stream_index()));
                sensor.on_video_frame({pixels,[](void* p){delete[] static_cast<uint8_t*>(p);},width,1,
                    i*1000.0/30,RS2_TIMESTAMP_DOMAIN_GLOBAL_TIME,i,profile,0});
            }
            for (auto profile : {gyro,accel}) {
                auto motion = new rs2_vector{float(i),.5f,-.25f};
                sensor.on_motion_frame({motion,[](void* p){delete static_cast<rs2_vector*>(p);},
                    i*1000.0/30,RS2_TIMESTAMP_DOMAIN_GLOBAL_TIME,i,profile});
            }
            auto p = new rs2_pose{};
            p->translation.x = i*0.01f; p->rotation.w=1; p->tracker_confidence=3; p->mapper_confidence=2;
            sensor.on_pose_frame({p,[](void* p){delete static_cast<rs2_pose*>(p);},i*1000.0/30,
                                 RS2_TIMESTAMP_DOMAIN_GLOBAL_TIME,i,pose});
        }
        recording_sensor.stop(); recording_sensor.close();
    }
    rs2::context context;
    auto playback = context.load_device(file);
    playback.set_real_time(false);
    auto sensor = playback.query_sensors().at(0);
    auto profiles = sensor.get_stream_profiles();
    if (profiles.size()!=5) throw std::runtime_error("Recorded stream profiles missing");
    bool passed = true;
    for (int cycle=0; cycle<3; ++cycle) {
        std::atomic<int> left_count{0},right_count{0},pose_count{0},gyro_count{0},accel_count{0},bad{0};
        playback.seek(std::chrono::nanoseconds(0));
        sensor.open(profiles);
        sensor.start([&](rs2::frame f){
            const int seq = int(f.get_frame_number());
            if (f.get_frame_timestamp_domain()!=RS2_TIMESTAMP_DOMAIN_GLOBAL_TIME) ++bad;
            if (auto p=f.as<rs2::pose_frame>()) {
                ++pose_count;
                if (std::abs(p.get_pose_data().translation.x-seq*0.01f)>1e-6f) ++bad;
            } else if (auto m=f.as<rs2::motion_frame>()) {
                if (m.get_profile().stream_type()==RS2_STREAM_GYRO) ++gyro_count; else ++accel_count;
                auto value=m.get_motion_data();
                if (std::abs(value.x-seq)>1e-6 || value.y!=.5f || value.z!=-.25f) ++bad;
            } else {
                const int index=f.get_profile().stream_index();
                if (index==1) ++left_count; else if (index==2) ++right_count; else ++bad;
                const auto* data=static_cast<const uint8_t*>(f.get_data());
                for(int i=0;i<width*height;++i) if (data[i] != uint8_t(seq+index)) { ++bad; break; }
            }
        });
        auto deadline = std::chrono::steady_clock::now()+std::chrono::seconds(5);
        while (std::chrono::steady_clock::now()<deadline && (left_count+right_count+pose_count+gyro_count+accel_count==0 || playback.current_status()!=RS2_PLAYBACK_STATUS_STOPPED))
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        sensor.stop(); sensor.close();
        std::cout << "synthetic bag roundtrip cycle=" << cycle << " left=" << left_count << " right=" << right_count
                  << " pose=" << pose_count << " gyro=" << gyro_count << " accel=" << accel_count << " bad_payloads=" << bad << '\n';
        passed &= left_count==frames && right_count==frames && pose_count==frames && gyro_count==frames && accel_count==frames && bad==0;
    }
    return passed ? 0 : 1;
} catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }

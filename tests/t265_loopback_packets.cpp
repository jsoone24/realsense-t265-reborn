#include "t265-loopback.h"
#include <iostream>
#include <limits>
#include <stdexcept>

using namespace t265;

static void require(bool value, const char* reason)
{
    if (!value) throw std::runtime_error(reason);
}

template<class F> static void rejects(F action)
{
    try { action(); }
    catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Malformed raw input was accepted");
}

int main()
{
    const uint8_t pixels[] = {10,20,30,40};
    // Independent literal bytes from the original libtm SendFrame layout:
    // little-endian length/IDs/time, payload-inclusive video metadata length.
    const std::vector<uint8_t> expected_video = {
        0x30,0,0,0, 0x11,0,0x23,0, 0xd0,0x12,0x13,0,0,0,0,0,
        0x60,0xe3,0x16,0,0,0,0,0, 4,3,2,1, 0x14,0,0,0,
        0xc8,0,0,0, 0,0,0xc0,0x3f, 4,0,0,0, 10,20,30,40};
    require(loopback::video(1,0x01020304,1.25,1.5,200,1.5,pixels,4) == expected_video,
            "Video wire bytes differ from the original SendFrame layout");
    const float xyz[] = {.25f,-.5f,1.f};
    const std::vector<uint8_t> expected_gyro = {
        0x34,0,0,0, 0x11,0,4,0, 0xd0,0x12,0x13,0,0,0,0,0,
        0x60,0xe3,0x16,0,0,0,0,0, 7,0,0,0, 4,0,0,0,
        0,0,0xc8,0x41, 12,0,0,0, 0,0,0x80,0x3e, 0,0,0,0xbf, 0,0,0x80,0x3f};
    require(loopback::motion(SensorType::Gyro,0,7,1.25,1.5,25,xyz) == expected_gyro,
            "Gyro wire bytes differ from the protocol");
    auto expected_accel = expected_gyro;
    expected_accel[6] = 5;
    require(loopback::motion(SensorType::Accelerometer,0,7,1.25,1.5,25,xyz) == expected_accel,
            "Accel sensor ID or motion units changed");
    rejects([&]{loopback::video(2,0,0,0,0,1,pixels,4);});
    rejects([&]{loopback::video(0,0,0,0,0,1,nullptr,4);});
    rejects([&]{loopback::video(0,0,0,0,0,1,pixels,0);});
    rejects([&]{loopback::video(0,0,0,0,0,1,pixels,848u*800u+1);});
    rejects([&]{loopback::video(0,uint64_t(1)<<32,0,0,0,1,pixels,4);});
    rejects([&]{loopback::motion(SensorType::Pose,0,0,0,0,0,xyz);});
    rejects([&]{loopback::motion(SensorType::Gyro,1,0,0,0,0,xyz);});
    rejects([&]{loopback::motion(SensorType::Gyro,0,0,0,0,0,nullptr);});
    rejects([]{loopback::nanoseconds(-1);});
    rejects([]{loopback::nanoseconds(std::numeric_limits<double>::infinity());});
    rejects([]{loopback::nanoseconds(std::numeric_limits<double>::quiet_NaN());});
    rejects([]{loopback::nanoseconds(1e20);});
    const float invalid_xyz[] = {0,std::numeric_limits<float>::quiet_NaN(),0};
    rejects([&]{loopback::motion(SensorType::Gyro,0,0,0,0,0,invalid_xyz);});
    rejects([&]{loopback::video(0,0,0,0,0,std::numeric_limits<float>::infinity(),pixels,4);});
    require(loopback::nanoseconds(1.2500001) == 1250000, "Sub-ns rounding changed");
    auto maximum = loopback::video(0,std::numeric_limits<uint32_t>::max(),0,0,0,1,pixels,4);
    require(maximum[24] == 255 && maximum[27] == 255, "uint32 maximum counter rejected");
    loopback::Timeline timeline;
    timeline.reset(1000);
    require(timeline.timestamp(2,1700000000000.) == 1000., "Host epoch was sent as device time");
    require(timeline.timestamp(2,1700000000005.) == 1005., "Relative input time changed");
    require(timeline.timestamp(2,1699999999998.) == 998., "Cross-stream early timestamp changed");
    rejects([&]{timeline.timestamp(0,1700000000006.);});
    timeline.reset(2000);
    require(timeline.timestamp(2,1700000000000.) == 2000., "Restart retained old time origin");
    rejects([&]{timeline.timestamp(2,std::numeric_limits<double>::quiet_NaN());});
    loopback::Timeline delayed;
    delayed.reset(1000);
    require(!delayed.has_origin(), "New timeline already has a raw origin");
    require(delayed.timestamp(2,1700000000000.,1075.) == 1075.,
            "Raw clock includes stale pre-start origin instead of first forwarding time");
    require(delayed.has_origin(), "First raw input did not establish origin");
    require(delayed.timestamp(2,1700000000005.,1100.) == 1080.,
            "Later callback delay changed source intervals");
    require(delayed.timestamp(2,1699999999998.,1101.) == 1073.,
            "Cross-stream source timing was flattened");
    rejects([&]{delayed.timestamp(0,1700000000006.,1102.);});
    rejects([&]{delayed.timestamp(2,1700000000006.,-1.);});
    rejects([&]{delayed.timestamp(2,1700000000006.,std::numeric_limits<double>::quiet_NaN());});
    delayed.reset(2000);
    require(delayed.timestamp(2,1700000000000.,2050.) == 2050.,
            "Restart retained previous first-forward origin");
    std::cout << "PASS:3 golden raw packets,14 malformed inputs,timestamp/counter boundaries,shared device timeline\n";
}

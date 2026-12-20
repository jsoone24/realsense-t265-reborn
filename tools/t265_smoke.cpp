// Original project code. Camera identifiers and frame payloads are never printed.
#include <librealsense2/rs.hpp>
#include <json.hpp>
#include <chrono>
#include <cmath>
#include <csignal>
#include <filesystem>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <thread>
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

using json = nlohmann::json;
using Clock = std::chrono::steady_clock;
static volatile std::sig_atomic_t interrupted = 0;
static void interrupt(int) { interrupted = 1; }

struct DeviceLock {
    int fd = -1;
    explicit DeviceLock(bool live) {
        if (!live) return;
        std::filesystem::create_directories("private");
        fd = ::open("private/t265-collector.lock", O_CREAT | O_RDWR, 0600);
        if (fd < 0 || flock(fd, LOCK_EX | LOCK_NB) != 0)
            throw std::runtime_error("Another collector owns the T265 or the lock is unavailable");
    }
    ~DeviceLock() { if (fd >= 0) ::close(fd); }
};

struct Statistics {
    uint64_t count = 0, gaps = 0, reordered = 0, nonfinite = 0, last_sequence = 0;
    uint64_t image_hash = 14695981039346656037ull;
    uint64_t image_bytes = 0;
    double first_ms = 0, last_ms = 0;
    std::set<int> domains;
    void accept(const rs2::frame& frame, bool hash_images=false) {
        double timestamp = frame.get_timestamp();
        auto sequence = frame.get_frame_number();
        if (count) {
            if (sequence <= last_sequence || timestamp < last_ms) ++reordered;
            if (sequence > last_sequence + 1) gaps += sequence - last_sequence - 1;
        } else first_ms = timestamp;
        ++count;
        last_ms = timestamp;
        last_sequence = sequence;
        domains.insert(frame.get_frame_timestamp_domain());
        if (!std::isfinite(timestamp)) ++nonfinite;
        auto check = [&](rs2_vector v) {
            if (!(std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z))) ++nonfinite;
        };
        if (auto pose = frame.as<rs2::pose_frame>()) {
            auto p = pose.get_pose_data();
            check(p.translation); check(p.velocity); check(p.acceleration);
            check(p.angular_velocity); check(p.angular_acceleration);
            if (!(std::isfinite(p.rotation.x) && std::isfinite(p.rotation.y)
                  && std::isfinite(p.rotation.z) && std::isfinite(p.rotation.w))) ++nonfinite;
        }
        if (auto motion = frame.as<rs2::motion_frame>()) check(motion.get_motion_data());
        if (auto video = frame.as<rs2::video_frame>(); video && hash_images) {
            const auto bytes = size_t(video.get_stride_in_bytes()) * video.get_height();
            const auto pixels = static_cast<const uint8_t*>(video.get_data());
            for (size_t i=0;i<bytes;++i) { image_hash ^= pixels[i]; image_hash *= 1099511628211ull; }
            image_bytes += bytes;
        }
    }
    json report() const {
        return {{"count",count},{"sequence_gaps",gaps},{"reordered",reordered},
                {"nonfinite",nonfinite},{"first_sensor_ms",first_ms},{"last_sensor_ms",last_ms},
                {"timestamp_domains",domains},{"image_bytes",image_bytes},
                {"image_fnv1a64",image_bytes ? std::to_string(image_hash) : "NOT_APPLICABLE"},
                {"observed_sensor_hz",last_ms > first_ms ? (count-1)*1000.0/(last_ms-first_ms) : 0.0}};
    }
};

struct Sensors {
    std::vector<rs2::sensor> opened, running;
    bool close() noexcept {
        bool ok = true;
        for (auto& s : running) { try { s.stop(); } catch (...) { ok = false; } }
        running.clear();
        for (auto& s : opened) { try { s.close(); } catch (...) { ok = false; } }
        opened.clear();
        return ok;
    }
    ~Sensors() { close(); }
};

struct FirmwareLoopback {
#ifdef REBORN_T265_FIRMWARE_LOOPBACK
    rs2::tm2 device;
    bool enabled = false;
    FirmwareLoopback(const rs2::device& source, const std::string& file)
        : device(source.as<rs2::tm2>()) {
        if (file.empty()) return;
        if (!device) throw std::runtime_error("Firmware loopback requires the physical T265");
        device.enable_loopback(file);
        enabled = true;
    }
    bool close() noexcept {
        if (!enabled) return true;
        try { device.disable_loopback(); enabled = false; return true; }
        catch (...) { return false; }
    }
    ~FirmwareLoopback() { close(); }
#else
    FirmwareLoopback(const rs2::device&, const std::string& file) {
        if (!file.empty())
            throw std::runtime_error("Selected SDK has no T265 firmware-loopback backend");
    }
    bool close() noexcept { return true; }
#endif
};

struct Notifications {
    std::mutex mutex;
    std::vector<std::string> errors;
};

static bool wanted(rs2_stream type) {
    return type == RS2_STREAM_POSE || type == RS2_STREAM_GYRO ||
           type == RS2_STREAM_ACCEL || type == RS2_STREAM_FISHEYE;
}

int main(int argc, char** argv) try {
    int seconds = 10, cycles = 3;
    bool hash_images = false;
    std::string bag, playback_file, loopback_file, sdk_log;
    for (int i=1; i<argc; ++i) {
        const std::string a = argv[i];
        if (a == "--help") {
            std::cout << "t265-smoke [--seconds 1..120] [--cycles 1..10] [--record private/file.bag | --playback file.bag | --firmware-loopback private/file.bag] [--image-hash] [--sdk-log private/file.log]\n";
            return 0;
        }
        if (a == "--image-hash") { hash_images = true; continue; }
        if (i+1 >= argc) throw std::runtime_error("Missing argument value");
        if (a == "--seconds") seconds = std::stoi(argv[++i]);
        else if (a == "--cycles") cycles = std::stoi(argv[++i]);
        else if (a == "--record") bag = argv[++i];
        else if (a == "--playback") playback_file = argv[++i];
        else if (a == "--firmware-loopback") loopback_file = argv[++i];
        else if (a == "--sdk-log") sdk_log = argv[++i];
        else throw std::runtime_error("Unknown argument");
    }
    if (seconds < 1 || seconds > 120 || cycles < 1 || cycles > 10
        || int(!bag.empty()) + int(!playback_file.empty()) + int(!loopback_file.empty()) > 1)
        throw std::runtime_error("Invalid bounded-run configuration");
    if (!loopback_file.empty()) {
        const auto path = std::filesystem::weakly_canonical(loopback_file);
        const auto relative = path.lexically_relative(std::filesystem::weakly_canonical("private"));
        if (relative.empty() || *relative.begin() == ".." || !std::filesystem::is_regular_file(path))
            throw std::runtime_error("Firmware loopback needs a private existing same-camera SDK bag");
    }
    if (!bag.empty()) {
        const auto root = std::filesystem::weakly_canonical("private");
        const auto path = std::filesystem::weakly_canonical(bag);
        const auto rel = path.lexically_relative(root);
        if (rel.empty() || *rel.begin() == ".." || std::filesystem::exists(path))
            throw std::runtime_error("Recording must be a new file below the repository private directory");
        std::filesystem::create_directories(path.parent_path());
    }
    std::signal(SIGINT, interrupt); std::signal(SIGTERM, interrupt);
    DeviceLock lock(playback_file.empty());
    if (!sdk_log.empty()) rs2::log_to_file(RS2_LOG_SEVERITY_DEBUG,sdk_log.c_str());
    rs2::context context;
    rs2::device device;
    if (!playback_file.empty()) device = context.load_device(playback_file);
    else {
        const auto deadline = Clock::now() + std::chrono::seconds(20);
        do {
            for (auto candidate : context.query_devices()) {
                bool is_t265 = candidate.supports(RS2_CAMERA_INFO_PRODUCT_ID) &&
                    std::string(candidate.get_info(RS2_CAMERA_INFO_PRODUCT_ID)) == "0B37";
                if (is_t265) { device = candidate; break; }
            }
            if (!device) std::this_thread::sleep_for(std::chrono::milliseconds(250));
        } while (!device && !interrupted && Clock::now() < deadline);
    }
    if (!device) {
        std::cout << json({{"status","BLOCKED"},{"reason","No T265 accessible to the selected SDK"},
                           {"sdk",RS2_API_VERSION_STR}}).dump(2) << '\n';
        return 2;
    }
    json result = {{"schema_version",1},{"sdk",RS2_API_VERSION_STR},
                   {"mode",!loopback_file.empty()?"firmware-loopback":playback_file.empty()?"device":"sdk-playback"},
                   {"cycles",json::array()}};
    bool pass = true;
    for (int cycle=0; cycle<cycles && !interrupted; ++cycle) {
        std::map<std::string,Statistics> stats;
        std::mutex mutex;
        std::unique_ptr<rs2::recorder> recorder;
        if (!bag.empty() && cycle==0) recorder = std::make_unique<rs2::recorder>(bag,device,false);
        rs2::device active = recorder ? *recorder : device;
        auto playback = active.as<rs2::playback>();
        if (playback) { playback.set_real_time(false); playback.seek(std::chrono::nanoseconds(0)); }
        FirmwareLoopback firmware_loopback(active, loopback_file);
        Sensors sensors;
        auto notifications = std::make_shared<Notifications>();
        json profiles = json::array();
        for (auto sensor : active.query_sensors()) {
            std::vector<rs2::stream_profile> selected;
            std::set<std::pair<int,int>> keys;
            for (const auto& p : sensor.get_stream_profiles()) {
                if (!wanted(p.stream_type()) || !keys.emplace(p.stream_type(),p.stream_index()).second) continue;
                selected.push_back(p);
                json profile = {{"stream",rs2_stream_to_string(p.stream_type())},{"index",p.stream_index()},
                                {"format",rs2_format_to_string(p.format())},{"nominal_fps",p.fps()}};
                if (auto video = p.as<rs2::video_stream_profile>()) {
                    auto k = video.get_intrinsics();
                    profile["intrinsics"] = {{"width",k.width},{"height",k.height},{"fx",k.fx},{"fy",k.fy},
                                              {"cx",k.ppx},{"cy",k.ppy},{"distortion",int(k.model)},
                                              {"coefficients",std::vector<float>(k.coeffs,k.coeffs+5)}};
                }
                profiles.push_back(profile);
            }
            if (selected.empty()) continue;
            sensor.set_notifications_callback([notifications](const rs2::notification& notice) {
                if (notice.get_category() == RS2_NOTIFICATION_CATEGORY_HARDWARE_ERROR) {
                    std::lock_guard<std::mutex> guard(notifications->mutex);
                    if (notifications->errors.size() < 64)
                        notifications->errors.push_back(notice.get_description());
                }
            });
            sensor.open(selected); sensors.opened.push_back(sensor);
        }
        const auto begin = Clock::now();
        for (auto& sensor : sensors.opened) {
            sensor.start([&](rs2::frame frame) {
                auto p = frame.get_profile();
                std::string key = std::string(rs2_stream_to_string(p.stream_type()))+":"+std::to_string(p.stream_index());
                std::lock_guard<std::mutex> guard(mutex);
                stats[key].accept(frame, hash_images);
            });
            sensors.running.push_back(sensor);
        }
        while (!interrupted && Clock::now()-begin < std::chrono::seconds(seconds)) {
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            if (playback && playback.current_status()==RS2_PLAYBACK_STATUS_STOPPED) break;
        }
        const bool sensor_closed = sensors.close();
        const bool loopback_closed = firmware_loopback.close();
        const bool closed = sensor_closed && loopback_closed;
        recorder.reset(); // Flush SDK recording before reporting success.
        json streams = json::object();
        for (const auto& pair : stats) {
            streams[pair.first] = pair.second.report();
            pass &= pair.second.nonfinite==0 && pair.second.reordered==0;
        }
        for (const auto* required : {"Pose:0","Gyro:0","Accel:0","Fisheye:1","Fisheye:2"})
            pass &= stats[required].count > 0;
        pass &= closed;
        std::vector<std::string> hardware_errors;
        { std::lock_guard<std::mutex> guard(notifications->mutex); hardware_errors = notifications->errors; }
        pass &= hardware_errors.empty();
        result["cycles"].push_back({{"cycle",cycle},{"profiles",profiles},{"streams",streams},
            {"host_elapsed_s",std::chrono::duration<double>(Clock::now()-begin).count()},
            {"hardware_errors",hardware_errors},{"clean_shutdown",closed}});
    }
    pass &= !interrupted && result["cycles"].size()==size_t(cycles);
    result["status"] = pass ? "PASS" : "FAIL";
    result["scope"] = "Stream presence, finite fields, ordering and shutdown only; no position accuracy claim";
    std::cout << result.dump(2) << '\n';
    return pass ? 0 : 1;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}

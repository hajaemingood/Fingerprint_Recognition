#include "bank.h"
#include "kisa_library.h"
#include "tiff_image.h"
#include <chrono>
#include <iomanip>
#include <iostream>
#include <numeric>
using namespace study;
using Clock = std::chrono::steady_clock;
double ms(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}
int main(int argc, char **argv) {
    try {
        if (argc != 3)
            throw std::runtime_error("noisy_timing TAG DLL");
        KisaLibrary lib(argv[2]);
        const auto dir = root / "timing";
        fs::create_directories(dir);
        std::ofstream out(dir / (std::string(argv[1]) + ".csv"));
        out << "arm,db,operation,unit,n,mean,median,p95,mean_template_bytes\n" << std::setprecision(12);
        std::vector<unsigned char> buffer(1000000);
        auto extract = [&](const fvc::GrayImage &im, int role, std::vector<unsigned char> &bytes) {
            auto pixels = im.pixels;
            int size = 0, e = 0;
            char message[256]{};
            auto start = Clock::now();
            auto ok =
                (role ? lib.attempt : lib.enroll)(im.type, pixels.data(), buffer.data(), &size, &e, message);
            double t = ms(start);
            if (ok != 1 || e || size <= 0 || size > int(buffer.size()))
                throw std::runtime_error("Timing extraction failed");
            bytes.assign(buffer.begin(), buffer.begin() + size);
            return t;
        };
        std::vector<unsigned char> temp;
        auto first = fvc::readTiff(fs::path("data/fvc") / databases[0] / "101_1.tif");
        double cold = extract(first, 0, temp);
        out << argv[1] << ",process,cold_enroll,ms,1," << cold << ',' << cold << ',' << cold << ','
            << temp.size() << '\n';
        for (const auto &db : databases) {
            std::array<std::vector<double>, 3> duration;
            std::vector<Item> bank;
            double bytes = 0;
            for (unsigned finger = 101; finger <= 110; ++finger)
                for (unsigned shot : {3u, 4u}) {
                    auto path = root / "images" / "mixed-3301" / db /
                                (std::to_string(finger) + "_" + std::to_string(shot) + ".tif");
                    auto im = fvc::readTiff(path);
                    Item item;
                    for (int role : {0, 1})
                        duration[role].push_back(extract(im, role, item.bytes[role]));
                    bytes += item.bytes[0].size();
                    bank.push_back(std::move(item));
                }
            for (size_t i = 0; i < bank.size(); ++i)
                for (size_t j = i + 1; j < bank.size(); ++j) {
                    double score = 0;
                    int e = 0;
                    char message[256]{};
                    auto start = Clock::now();
                    auto ok =
                        lib.compare(bank[i].bytes[0].data(), bank[j].bytes[1].data(), &score, &e, message);
                    duration[2].push_back(ms(start) * 1000);
                    if (ok != 1 || e)
                        throw std::runtime_error("Timing comparison failed");
                }
            for (int role : {0, 1, 2}) {
                auto &times = duration[role];
                std::sort(times.begin(), times.end());
                auto n = times.size();
                out << argv[1] << ',' << db << ','
                    << std::array<const char *, 3>{"enroll", "attempt", "compare"}[role] << ','
                    << (role == 2 ? "us" : "ms") << ',' << n << ','
                    << std::accumulate(times.begin(), times.end(), 0.) / n << ','
                    << (times[(n - 1) / 2] + times[n / 2]) / 2 << ',' << times[(95 * n + 99) / 100 - 1] << ','
                    << bytes / bank.size() << '\n';
            }
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

#include "bank.h"
#include "feature/deepprint_alignment.h"
#include "feature/median3.h"
#include "feature/ridge_coherence.h"
#include "feature/bright_background.h"
#include "id_noise.h"
#include "research_data.h"
#include "training.h"
#include <iomanip>
#include <iostream>

namespace fs = std::filesystem;
const auto dir = study::root / "id-study";
const auto model = study::root / "training" / "4-independent.onnx";

int main(int argc, char **argv) {
    try {
        fs::create_directories(dir);
        const auto tapped = dir / "backbone.onnx";
        if (argc == 4 && std::string(argv[1]) == "tap") {
            research::exposeOutputs(argv[2], argv[3],
                                    {{research::textureInput,{1,1536}}, {research::minutiaInput,{1,1024}}});
            return 0;
        }
        if (argc == 2 && std::string(argv[1]) == "graph") {
            if (!fs::exists(tapped))
                research::exposeOutputs(
                    model, tapped,
                    {{research::textureInput, {1, 1536}}, {research::minutiaInput, {1, 1024}}});
            return 0;
        }
        if (argc < 4)
            throw std::runtime_error("id_features graph | DB SEED MODE...");
        const bool masked = std::string(argv[1]) == "masked";
        const bool trial = std::string(argv[1]) == "trial";
        const int first = trial ? 5 : masked ? 2 : 1;
        if (argc < first + 3) throw std::runtime_error("Expected DB SEED MODE");
        std::string db = argv[first];
        const std::string arm = trial ? argv[4] : "";
        const bool customGate = arm.rfind("gate:", 0) == 0;
        const bool gate = arm == "gate" || customGate;
        double coherence = .18;
        if (customGate) {
            size_t consumed = 0;
            coherence = std::stod(arm.substr(5), &consumed);
            if (consumed != arm.size() - 5 || !(coherence >= 0. && coherence <= 1.))
                throw std::runtime_error("Invalid ridge coherence threshold");
        }
        if (trial && ((!gate && arm != "ordinary") || (gate && db != study::databases[1])))
            throw std::runtime_error("Expected ordinary or FVC2002 gate feature input");
        if (masked && db != study::databases[1]) throw std::runtime_error("Mask candidate applies to FVC2002");
        int seed = std::stoi(argv[first+1]);
        research::Inference net(trial ? fs::path(argv[2]) : tapped, trial ? 2 : 4);
        auto path = trial ? fs::path(argv[3]) : (masked ? study::root / "refinement/masked" : dir / "features") / db;
        fs::create_directories(path);
        for (int arg = first+2; arg < argc; ++arg) {
            std::string mode = argv[arg];
            auto stem = path / (std::to_string(seed) + "-" + mode);
            auto output = stem.string() + ".f32";
            if (fs::exists(output) && fs::file_size(output) == 80 * 2560 * sizeof(float))
                continue;
            bool draw = mode.rfind("draw", 0) == 0;
            const bool trainGaussian = trial && (mode == "train-g40" || mode == "train-g5");
            const int sigma = mode == "train-g5" ? 5 : 40;
            std::ofstream bytes(output + ".tmp", std::ios::binary);
            std::ofstream recipes(stem.string() + ".csv.tmp");
            recipes << "db,mode,finger,shot,kind,strength,pixel_seed\n" << std::setprecision(17);
            for (unsigned i = 0; i < 80; ++i) {
                unsigned finger = 101 + i / 8, shot = 1 + i % 8;
                auto file = db + "/" + std::to_string(finger) + "_" + std::to_string(shot) + ".tif";
                auto root = draw || trainGaussian || mode == "clean"
                                ? fs::path("data/fvc")
                                : study::root / "images" / (mode + "-" + std::to_string(seed));
                auto image = fvc::readTiff(root / file);
                if (trainGaussian) {
                    auto key = fvc::noiseSeed(seed, file+"/"+mode, 0);
                    fvc::addGaussianNoise(image.pixels, sigma, key);
                    recipes << db << ',' << mode << ',' << finger << ',' << shot << ",0," << sigma << ',' << key << '\n';
                } else if (draw) {
                    auto rngSeed = fvc::noiseSeed(seed, file + "/" + mode, 0);
                    std::mt19937_64 rng(rngSeed);
                    unsigned kind = std::uniform_int_distribution<unsigned>(0, 2)(rng);
                    static constexpr double low[]{3., .005, .05}, high[]{45., .07, .22};
                    double strength = std::uniform_real_distribution<double>(low[kind], high[kind])(rng);
                    auto key = rng();
                    idstudy::corrupt(image.pixels, kind, strength, key);
                    recipes << db << ',' << mode << ',' << finger << ',' << shot << ',' << kind << ','
                            << strength << ',' << key << '\n';
                }
                if (image.type == 2)
                    image.pixels = fingerprint::median3(image.pixels.data(), image.width, image.height);
                if (masked)
                    fingerprint::whitenBrightBackground(image.pixels, image.width, image.height);
                auto input = research::imageInput(image, image.type == 3 ? "roi-20" : "standard");
                if (image.type == 3)
                    input = fingerprint::alignInput(input, "half-center");
                research::Outputs features;
                if (trial) {
                    auto mask = gate ? fingerprint::ridgeCoherenceGate(input, coherence) : std::vector<float>(input.size(),1.f);
                    features = net.run(input, {research::textureInput, research::minutiaInput}, {{"study_mask",&mask}});
                } else {
                    features = net.run(input, {research::textureInput, research::minutiaInput});
                }
                for (auto name : {research::textureInput, research::minutiaInput}) {
                    const auto &v = features.at(name);
                    if (v.size() != (name == research::textureInput ? 1536u : 1024u))
                        throw std::runtime_error("Incorrect feature shape");
                    bytes.write(reinterpret_cast<const char *>(v.data()), v.size() * sizeof(float));
                }
            }
            bytes.close();
            recipes.close();
            if (!bytes || !recipes)
                throw std::runtime_error("Feature write failed");
            fs::rename(stem.string() + ".csv.tmp", stem.string() + ".csv");
            fs::rename(output + ".tmp", output);
            std::cout << db << " " << seed << " " << mode << std::endl;
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

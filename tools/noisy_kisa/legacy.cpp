#include "cache.h"
#include "bank.h"
#include <iostream>
// Recover the actual archived augmentation recipes for the old-augmentation control.
int main() {
    try {
        const std::filesystem::path model = "models/release/deepprint_texminu_512.onnx";
        const std::filesystem::path source = "experiments/augmentation";
        const auto output = study::root / "legacy";
        std::filesystem::create_directories(output);
        research::Inference session(model, 2);
        std::map<std::pair<std::string, std::string>, std::map<std::pair<int, int>, std::filesystem::path>>
            paths;
        for (const auto directory :
             {"fvc-robustness-verify", "fvc-high-noise-seed42", "fvc-high-noise-seed43"}) {
            const auto manifest = source / directory / "manifest.csv";
            for (auto &row : research::csv(manifest)) {
                std::string name = research::conditionName(row);
                if (name == "original")
                    continue;
                paths[{row.at("database"), name}]
                     [{std::stoi(row.at("finger_id")), std::stoi(row.at("impression"))}] =
                         manifest.parent_path() / row.at("probe");
            }
        }
        std::ofstream manifest(output / "manifest.csv");
        manifest << "db,variant,finger,shot,tiff_sha256\n";
        auto modelHash = deepprint::sha256(model);
        for (auto &db : study::databases)
            for (auto &group : research::settings(40))
                for (auto &name : group) {
                    auto file = output / (db + "_" + name + ".f32");
                    auto &bank = paths.at({db, name});
                    if (bank.size() != 80)
                        throw std::runtime_error("Incomplete legacy augmentation");
                    std::string identity = modelHash;
                    for (auto &[sample, path] : bank) {
                        auto hash = deepprint::sha256(path);
                        identity += hash;
                        manifest << db << ',' << name << ',' << sample.first << ',' << sample.second << ','
                                 << hash << '\n';
                    }
                    auto marker = file.string() + ".id";
                    if (std::filesystem::exists(file) && std::filesystem::exists(marker) &&
                        deepprint::readFile(marker) == identity)
                        continue;
                    std::string bytes;
                    for (auto &[sample, path] : bank) {
                        auto raw = fvc::readTiff(path);
                        auto input = research::imageInput(raw, research::deployed(raw.type));
                        auto feature = session.run(input, {"embedding"}).at("embedding");
                        if (feature.size() != 512)
                            throw std::runtime_error("Unexpected embedding");
                        bytes.append(reinterpret_cast<const char *>(feature.data()),
                                     feature.size() * sizeof(float));
                    }
                    deepprint::writeNew(file, bytes);
                    deepprint::writeNew(marker, identity);
                    std::cout << db << ' ' << name << std::endl;
                }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

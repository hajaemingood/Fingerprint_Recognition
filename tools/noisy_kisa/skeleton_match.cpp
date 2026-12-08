#include "matching/minutiae_geometry.h"
#include "feature/skeleton_minutiae.h"
#include "image_transform.h"
#include "research_data.h"
#include "tiff_image.h"
#include <fstream>
#include <iomanip>
#include <iostream>

namespace {
geometry::Map extract(const fvc::GrayImage& image, research::Inference* model) {
    if (model) {
        auto input=research::imageInput(image,research::deployed(image.type));
        const std::string heat="study_map_3", foreground="/binarize/Pad_1_output_0";
        auto output=model->run(input,{heat,foreground});
        if (output.at(heat).size()!=6*129*129 || output.at(foreground).size()!=299*299)
            throw std::runtime_error("Unexpected map head dimensions");
        return geometry::peaks(output.at(heat),output.at(foreground));
    }
    return fingerprint::skeletonMinutiae(image.pixels.data(), image.width, image.height);
}
}

int main(int argc,char** argv) {
    try {
        if (argc!=3 && argc!=5 && argc!=6)
            throw std::runtime_error("Expected image directory, output CSV, optional mask, angle and map model");
        const int mask=argc>=5 ? std::stoi(argv[3]) : 1023;
        const int angle=argc>=5 ? std::stoi(argv[4]) : 0;
        std::unique_ptr<research::Inference> model;
        if (argc==6) model=std::make_unique<research::Inference>(argv[5],2);
        if (mask<=0 || mask>1023) throw std::runtime_error("Invalid finger mask");
        std::array<geometry::Map,80> maps, rotated;
        const auto& probes=angle ? rotated : maps;
        for (int i=0;i<80;++i) {
            if (!(mask & (1<<(i/8)))) continue;
            const auto name=std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif";
            auto image=fvc::readTiff(std::filesystem::path(argv[1])/name);
            maps[i]=extract(image,model.get());
            if (angle) {
                fvc::Rotation(angle).apply(image,0);
                rotated[i]=extract(image,model.get());
            }
        }
        std::ofstream scores(argv[2]);
        scores << "i,j,valid,local,pairs_ab,pairs_ba,typed_ab,typed_ba,overlap_ab,overlap_ba\n"
               << std::setprecision(12);
        for(size_t i=0;i<maps.size();++i) for(size_t j=i+1;j<maps.size();++j) {
            if (!(mask & (1<<(i/8))) || !(mask & (1<<(j/8)))) continue;
            geometry::MatchEvidence ab, ba;
            const auto forward=geometry::directed(maps[i],probes[j], &ab);
            const auto reverse=geometry::directed(probes[j],maps[i], &ba);
            scores<<i<<','<<j<<','<<(forward.valid && reverse.valid)<<','<<(forward.score+reverse.score)/2
                  <<','<<ab.pairs<<','<<ba.pairs<<','<<ab.agreeingTypes<<','<<ba.agreeingTypes
                  <<','<<ab.foregroundOverlap<<','<<ba.foregroundOverlap<<'\n';
        }
        scores.close();
        if (!scores) throw std::runtime_error("Could not write pair scores");
    } catch(const std::exception& error) {std::cerr<<error.what()<<'\n';return 1;}
}

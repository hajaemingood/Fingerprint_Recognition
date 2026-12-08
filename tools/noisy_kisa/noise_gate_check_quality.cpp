// Independent pixel check: select the median directly instead of binning it as the DLL does.
#include "tiff_image.h"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

int main(int argc,char** argv) {
    try {
        if(argc!=3)throw std::runtime_error("expected image directory and inclusion mask");
        const int mask=std::stoi(argv[2]);
        for(int i=0;i<80;++i) {
            if(!(mask&(1<<(i/8))))continue;
            const auto name=std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif";
            const auto image=fvc::readTiff(std::filesystem::path(argv[1])/name);
            const int w=image.width,h=image.height;
            std::vector<int> differences;
            for(int y=h/4;y+1<3*h/4;y+=2)for(int x=w/4;x+1<3*w/4;x+=2) {
                const auto* p=image.pixels.data()+y*w+x;
                differences.push_back(std::abs((p[0]-p[w])-(p[1]-p[w+1])));
            }
            auto mid=differences.begin()+(differences.size()-1)/2;
            std::nth_element(differences.begin(),mid,differences.end());
            std::cout<<i<<','<<std::min(255,*mid)<<'\n';
        }
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}

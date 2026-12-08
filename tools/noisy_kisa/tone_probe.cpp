#include "tone_detail.h"
#include "tiff_image.h"
#include "image_transform.h"
#include <iostream>
#include <stdexcept>

int main(int argc,char** argv) {
    try {
        if(argc!=4)throw std::runtime_error("expected directory, mask and angle");
        const int mask=std::stoi(argv[2]),angle=std::stoi(argv[3]);
        for(int i=0;i<80;++i)if(mask&(1<<(i/8))) {
            auto image=fvc::readTiff(std::filesystem::path(argv[1])/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif"));
            if(angle)fvc::Rotation(angle).apply(image,0);
            const auto f=tone_detail::measure(image.pixels.data(),image.width,image.height);
            std::cout<<i<<','<<f.q<<','<<f.darkDetail<<','<<f.brightDetail<<','<<f.darkLevel<<','<<f.brightLevel
                     <<','<<f.slope<<','<<f.valid<<'\n';
        }
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}

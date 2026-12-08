#include "median3.h"
#include "release-mask.h"
#include "candidate-mask.h"
#include <array>

// These headers instrument the two compiled pixel loops immediately after their gates.
extern "C" __declspec(dllexport) void checkMask(const unsigned char* image, int w, int h, int* out) {
    auto median=fingerprint::median3(image,w,h);
    constexpr double cutoff=21.09145;
    std::fill_n(out,7,0);
    out[0]=fingerprint::medianResidual(image,median)>=cutoff;
    if (!out[0]) return;
    std::vector<unsigned char> oldMask(w*h), newMask(w*h);
    auto base=releaseAudit::denoiseAlongRidges(image,median,w,h,cutoff,oldMask.data(),out+1);
    auto next=candidateAudit::denoiseAlongRidges(image,median,w,h,cutoff,newMask.data(),out+2);
    for (int i=0;i<w*h;++i) {
        out[3]+=oldMask[i]!=newMask[i];
        out[4]+=!oldMask[i] && base[i]!=next[i];
        out[5]+=base[i]!=next[i];
        out[6]+=oldMask[i];
    }
}

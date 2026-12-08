"""Apply small, checked hooks to a copy of the immutable release sources."""
from difflib import unified_diff

def apply(root,patch):
    edits={}
    def change(name,old,new):
        p=root/'src/feature'/name
        if p not in edits:edits[p]=p.read_text()
        s=p.read_text()
        assert s.count(old)==1,(name,old)
        p.write_text(s.replace(old,new))
    sig='int marginPercent, bool bicubic)'
    change('deepprint_preprocessing.h',sig,sig[:-1]+', int offsetPercent=0, int* roiWidth=nullptr)')
    change('deepprint_preprocessing.cpp',sig+'\n{\n    std::vector<unsigned char> filtered;',sig[:-1]+', int offsetPercent, int* roiWidth)\n{\n    std::vector<unsigned char> filtered;')
    change('deepprint_preprocessing.cpp','    const int side = std::max(crop.width, crop.height);','''    if (roiWidth) *roiWidth = crop.width;
    const int offset = static_cast<int>(std::lround(crop.width * offsetPercent / 100.0));
    const int side = std::max(crop.width, crop.height);''')
    change('deepprint_preprocessing.cpp','const float pixel = column >= 0 && column < crop.width ? line[column] / 255.0f : 1.0f;', '''const int sourceX = crop.left + column + offset;
                const float pixel = column >= 0 && column < crop.width && sourceX >= 0 && sourceX < format.width
                    ? line[column + offset] / 255.0f : 1.0f;''')
    change('deepprint_extractor.cpp','} // namespace\n\nbool extractFeatures','''#if FVC_NEXT_A || FVC_NEXT_VIEWS
#include "view_tensor_pool.h"
#endif
} // namespace

#if FVC_NEXT_VIEWS
extern "C" __declspec(dllexport) int StudyViews(const unsigned char* image, float* out, int* info) {
    try {
        auto views = threeViews(image, imageFormat(3), info);
        for (int k=0;k<3;++k) std::copy(views[k].begin(),views[k].end(),out+512*k);
        return 1;
    } catch (...) { return 0; }
}
#endif
bool extractFeatures''')
    change('deepprint_extractor.cpp','    auto input = preprocessDeepPrint(image, format, mode);','''#if FVC_NEXT_A
    if (iType == 3) {
        features = poolViews(threeViews(image, format, nullptr));
        return true;
    }
#endif
    auto input = preprocessDeepPrint(image, format, mode);''')
    change('directional_denoising.h','namespace fingerprint {','''#if FVC_NEXT_TENSOR || FVC_NEXT_DIAGNOSTICS
#include "view_tensor_direction.h"
#endif
namespace fingerprint {''')
    change('directional_denoising.h','int width, int height, double residualCutoff)','''int width, int height, double residualCutoff
#if FVC_NEXT_TENSOR || FVC_NEXT_DIAGNOSTICS
    , bool blend = FVC_NEXT_TENSOR, TensorLog* trace = nullptr
#endif
    )''')
    change('directional_denoising.h','const double normal = 0.5 * std::atan2(2 * xy, xx - yy);','''double normal = 0.5 * std::atan2(2 * xy, xx - yy);
#if FVC_NEXT_TENSOR || FVC_NEXT_DIAGNOSTICS
            if (blend) normal = neighborNormal(filtered,width,height,left,top,blockSize,xx-yy,2*xy,normal);
            if (trace) trace->push_back({top*width+left,normal});
#endif''')
    delta=[]
    for p,old in edits.items():
        name=p.relative_to(root).as_posix()
        delta.extend(unified_diff(old.splitlines(True),p.read_text().splitlines(True),'a/'+name,'b/'+name))
    patch.write_text(''.join(delta),encoding='utf-8')

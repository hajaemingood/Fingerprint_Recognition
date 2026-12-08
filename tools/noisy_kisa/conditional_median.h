#pragma once
#include "feature/median3.h"
#include <cstdint>

namespace study_median {
struct ForegroundLevel {
    double value;
    int blocks, rows, columns;
    bool valid() const { return blocks >= 8 && rows >= 4 && columns >= 4; }
};

inline ForegroundLevel foreground(const unsigned char* image, const std::vector<unsigned char>& filtered,
                                  int width, int height) {
    constexpr int size=16, area=size*size;
    std::vector<int> rowCount(height/size), columnCount(width/size);
    std::int64_t residual=0;
    int blocks=0;
    for (int by=0; by<height/size; ++by) for (int bx=0; bx<width/size; ++bx) {
        std::int64_t sum=0, squares=0;
        int dark=0, differences=0;
        for (int y=by*size;y<(by+1)*size;++y) for (int x=bx*size;x<(bx+1)*size;++x) {
            const int i=y*width+x, v=image[i];
            sum+=v; squares+=v*v; dark+=v<180;
            differences+=std::abs(v-int(filtered[i]));
        }
        if (area*squares-sum*sum<area*area*144 || dark*100<area*8) continue;
        ++blocks; ++rowCount[by]; ++columnCount[bx]; residual+=differences;
    }
    auto extent=[](const auto& counts) {
        return int(std::count_if(counts.begin(),counts.end(),[](int n){return n>=2;}));
    };
    return {blocks ? double(residual)/(blocks*area) : 0.,blocks,extent(rowCount),extent(columnCount)};
}
}

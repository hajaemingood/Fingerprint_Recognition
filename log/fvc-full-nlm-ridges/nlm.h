#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

inline unsigned char studyNlm(const std::vector<unsigned char>& image, int w, int h, int x, int y) {
    double weights = 0, weightedPixels = 0;
    auto pixel = [&](int col, int row) {
        return int(image[std::clamp(row,0,h-1)*w + std::clamp(col,0,w-1)]);
    };
    for (int dy=-3; dy<=3; ++dy) {
        for (int dx=-3; dx<=3; ++dx) {
            int ssd=0;
            for (int j=-1; j<=1; ++j) {
                for (int i=-1; i<=1; ++i) {
                    int difference=pixel(x+i,y+j)-pixel(x+dx+i,y+dy+j);
                    ssd+=difference*difference;
                }
            }
            const double weight=std::exp(-ssd/(9.0*12.0*12.0));
            weights+=weight;
            weightedPixels+=weight*pixel(x+dx,y+dy);
        }
    }
    return static_cast<unsigned char>(std::lround(weightedPixels/weights));
}

// Included in the extractor's private namespace in the isolated study build.
using Views = std::array<Features,3>;

Views threeViews(const unsigned char* image, ImageFormat format, int* info) {
    constexpr auto mode=DeepPrintPreprocessing::ForegroundCrop;
    int width=0;
    auto center=preprocessDeepPrintVariant(image,format,mode,12,20,false,0,&width);
    AlignmentInfo alignment{};
    center=alignInput(center,"half-center",&alignment);
    Views views{};
    runtime().extract(center,views[0],nullptr,3);
    if (info) { info[0]=width; info[1]=alignment.dx; info[2]=alignment.dy; }
    constexpr int side=kDeepPrintInputSize;
    for (int k=1;k<3;++k) {
        auto shifted=preprocessDeepPrintVariant(image,format,mode,12,20,false,k==1?-3:3);
        std::vector<float> aligned(side*side,1.f);
        for (int y=0;y<side;++y) for (int x=0;x<side;++x) {
            const int sx=x-alignment.dx,sy=y-alignment.dy;
            if (sx>=0 && sx<side && sy>=0 && sy<side) aligned[y*side+x]=shifted[sy*side+sx];
        }
        runtime().extract(aligned,views[k],nullptr,3);
    }
    return views;
}

Features poolViews(const Views& views) {
    Features result=views.front();
    for (int start : {0,256}) {
        std::array<double,256> sum{};
        double centerNorm=0;
        bool usable=true;
        for (int k=0;k<3;++k) {
            double norm=0;
            for (int j=0;j<256;++j) {
                const double x=views[k][start+j];
                norm+=x*x;
            }
            norm=std::sqrt(norm);
            if (norm==0) {usable=false;break;}
            if (k==0) centerNorm=norm;
            for (int j=0;j<256;++j) sum[j]+=views[k][start+j]/norm;
        }
        double length=0;
        for (double x:sum) length+=x*x;
        if (usable && length>0) {
            const double scale=centerNorm/std::sqrt(length);
            for (int j=0;j<256;++j) result[start+j]=static_cast<float>(sum[j]*scale);
        }
    }
    return result;
}

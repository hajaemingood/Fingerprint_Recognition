"""Probe the production crop functions and preceding impulse repair on development shots."""
from goal_banks import *

def audit():
    extractor=(ROOT/'src/feature/deepprint_extractor.cpp').read_text()
    repair=extractor.split('#if FINGERPRINT_FVC2004_IMPULSE_REPAIR',1)[1].split('#endif',1)[0]
    src=WORK/'crop_probe.cpp'
    src.write_text('''#define FINGERPRINT_FVC2004_STABLE_ROI 1
#include "feature/deepprint_preprocessing.cpp"
#include "tiff_image.h"
#include <iostream>
namespace fingerprint {
'''+repair+'''
void measure(const char* directory){
    for(int finger=102;finger<=110;finger+=2)for(int shot=1;shot<=8;++shot){
        auto image=fvc::readTiff(std::filesystem::path(directory)/(std::to_string(finger)+"_"+std::to_string(shot)+".tif"));
        const auto f=imageFormat(image.type);
        auto repaired=repairImpulseOutliers(image.pixels.data(),f);
        auto a=foregroundCrop(repaired.data(),f,20), b=stableForegroundCrop(repaired.data(),f,20);
        int pixels=0;
        for(size_t i=0;i<repaired.size();++i)pixels+=repaired[i]!=image.pixels[i];
        std::cout<<finger<<','<<shot<<','<<pixels<<','<<a.left<<','<<a.top<<','<<a.width<<','<<a.height
                 <<','<<b.left<<','<<b.top<<','<<b.width<<','<<b.height<<'\\n';
    }
}
}
int main(int argc,char**argv){if(argc!=2)return 1;fingerprint::measure(argv[1]);}
''')
    exe=WORK/'crop_probe.exe'
    run('g++','-std=c++17','-O3','-Iinclude','-Isrc','-Itools/fvc',src,'tools/fvc/tiff_image.cpp',
        '-lwindowscodecs','-lole32','-luuid','-o',exe)
    rows=[]
    for m,s in [('clean',0)]+[(m,s) for m in ('impulse','mixed') for s in DEV]:
        p=(ROOT/input_rows(DB[2],m,s)[1][0]['path']).parent
        for line in run(exe,p,capture_output=True,text=True).stdout.splitlines():
            i,j,n,*boxes=map(int,line.split(','))
            rows.append(dict(db=DB[2],mode=m,seed=s,finger=i,shot=j,repaired_pixels=n,changed=int(boxes[:4]!=boxes[4:]),
                             **dict(zip(('left','top','width','height','expanded_left','expanded_top','expanded_width','expanded_height'),boxes))))
    save('crop-observations.csv',rows)
if __name__=='__main__':audit()

// Included in the frozen deployment API translation unit after its original comparator.
namespace {
constexpr int envelopeSize=8;
constexpr int frameSize=fingerprint::kTemplateSize;
constexpr unsigned char compactHeader[]={'D','P','R','C',1,3,1,0};
constexpr unsigned char sensorThreeHeader[]={'D','P','T','M',3,3,0,2};

int extract(int type,const unsigned char* image,unsigned char* output,int* size,int* error,char* message) {
    if (type!=3 || !image || !output || !size) return extractBase(type,image,output,size,error,message);
    *size=0;
    try {
        const auto fmt=fingerprint::imageFormat(type);
        auto raw=output+envelopeSize;
        int n=0;
        if (!extractBase(type,image,raw,&n,error,message)) return 0;
        if (n!=frameSize) return report(3,"Unexpected raw template size",error,message);
        auto repaired=fingerprint::repairImpulse(image,fmt.width,fmt.height);
        bool dual=false;
        if (std::memcmp(image,repaired.data(),repaired.size())!=0) {
            std::array<unsigned char,frameSize> second{};
            if (!extractBase(type,repaired.data(),second.data(),&n,error,message)) return 0;
            if (n!=frameSize) return report(3,"Unexpected repair template size",error,message);
            dual=std::memcmp(second.data(),raw,frameSize)!=0;
            if (dual) std::memcpy(raw+frameSize,second.data(),frameSize);
        }
        std::memcpy(output,compactHeader,envelopeSize);
        output[6]=dual?2:1;
        *size=envelopeSize+(dual?2:1)*frameSize;
        return report(0,"",error,message);
    } catch (const std::exception& e) { return report(3,e.what(),error,message); }
      catch (...) { return report(3,"Repair extraction failed",error,message); }
}

struct Views { unsigned char* raw; unsigned char* repaired; bool wrapped; };
bool openViews(unsigned char* bytes,Views& v) {
    v={bytes,bytes,false};
    if (std::memcmp(bytes,"DPRC",4)) return true;
    if (bytes[4]!=1 || bytes[5]!=3 || (bytes[6]!=1 && bytes[6]!=2) || bytes[7]!=0) return false;
    v.raw=bytes+envelopeSize;
    v.repaired=bytes[6]==2?v.raw+frameSize:v.raw;
    v.wrapped=true;
    return !std::memcmp(v.raw,sensorThreeHeader,8) && !std::memcmp(v.repaired,sensorThreeHeader,8);
}
}

int __cdecl KISA_Compare(unsigned char* enroll,unsigned char* attempt,double* score,int* error,char* message) {
    if (!score || !enroll || !attempt) return compareBase(enroll,attempt,score,error,message);
    *score=0;
    Views a{},b{};
    if (!openViews(enroll,a) || !openViews(attempt,b)) return report(4,"Invalid repair template",error,message);
    double base=0,full=0;
    if (!compareBase(a.raw,b.raw,&base,error,message)) return 0;
    if (!a.wrapped || !b.wrapped || (a.raw==a.repaired && b.raw==b.repaired)) {
        *score=base;
        return 1;
    }
    if (!compareBase(a.repaired,b.repaired,&full,error,message)) return 0;
    if (full<=base) { *score=full; return 1; }
    if (a.raw!=a.repaired && b.raw!=b.repaired) {
        double left=0,right=0;
        if (!compareBase(a.repaired,b.raw,&left,error,message)) return 0;
        if (left>base) {
            if (!compareBase(a.raw,b.repaired,&right,error,message)) return 0;
            if (right>base) { *score=full; return 1; }
        }
    }
    *score=base;
    return 1;
}

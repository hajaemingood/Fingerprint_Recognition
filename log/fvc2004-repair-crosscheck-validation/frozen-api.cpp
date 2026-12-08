#include "feature/impulse_repair.h"
#include "image_format.h"
#define FINGERPRINT_DLL_EXPORTS
#include "kisa_api.h"

#include "feature/feature_extractor.h"
#include "feature/template_manager.h"
#if FINGERPRINT_SENSOR_FUSION
#include "feature/sensor_template.h"
#endif
#if FINGERPRINT_EXPERIMENT_GEOMETRY
#include "feature/spatial_template.h"
#endif
#include "matching/fingerprint_matcher.h"
#if FINGERPRINT_CONFIGURED_FUSION
#include "fvc_fusion_settings.h"
#include <algorithm>
#endif
#if FINGERPRINT_SENSOR_ADAPTER
#include "fvc2002_adapter_weights.h"
#endif

#include <cmath>
#include <cstdio>
#include <exception>

namespace {

#if FINGERPRINT_CONFIGURED_FUSION
double branchConcentration(const fingerprint::Features& v) {
    double result[2]{};
    for (int b=0;b<2;++b) {
        double energy=0, fourth=0;
        for (int i=0;i<256;++i) {
            const double value=v[b*256+i], square=value*value;
            energy+=square;
            fourth+=square*square;
        }
        result[b]=energy ? 256*fourth/(energy*energy) : 0;
    }
    return result[0]-result[1];
}
#endif

#if FINGERPRINT_SENSOR_ADAPTER
using AdapterMatrix = float[2][4096];

void adapt(fingerprint::Features& features, const AdapterMatrix& down, const AdapterMatrix& up)
{
    constexpr int width = 256;
    constexpr int rank = 16;
    for (int branch = 0; branch < 2; ++branch) {
        auto* values = features.data() + branch * width;
        float projected[rank]{};
        for (int r = 0; r < rank; ++r)
            for (int i = 0; i < width; ++i)
                projected[r] += down[branch][r * width + i] * values[i];
        for (int i = 0; i < width; ++i)
            for (int r = 0; r < rank; ++r)
                values[i] += up[branch][i * rank + r] * projected[r];
    }
}

void adaptSensorPair(int sensor, fingerprint::Features& gallery, fingerprint::Features& probe)
{
    const auto apply = [&](const AdapterMatrix& down, const AdapterMatrix& up) {
        adapt(gallery, down, up);
        adapt(probe, down, up);
    };
    if (sensor == 2)
        apply(fingerprint::sensorAdapter_down, fingerprint::sensorAdapter_up);
#ifdef FINGERPRINT_MULTI_SENSOR_ADAPTER
    if (sensor == 1)
        apply(fingerprint::fvc2000::sensorAdapter_down, fingerprint::fvc2000::sensorAdapter_up);
    if (sensor == 3)
        apply(fingerprint::fvc2004::sensorAdapter_down, fingerprint::fvc2004::sensorAdapter_up);
#endif
}
#endif

int report(int code, const char* message, int* errorCode, char* errorMessage)
{
    if (errorCode) {
        *errorCode = code;
    }
    if (errorMessage) {
        std::snprintf(errorMessage, 256, "%s", message);
    }
    return code == 0 ? 1 : 0;
}

int extract(int,const unsigned char*,unsigned char*,int*,int*,char*);
int extractBase(int iType, const unsigned char* image, unsigned char* output,
            int* outputSize, int* errorCode, char* errorMessage)
{
    if (outputSize) {
        *outputSize = 0;
    }
    if (!image || !output || !outputSize) {
        return report(1, "Missing image or template output", errorCode, errorMessage);
    }

    try {
        fingerprint::Features descriptor{};
#if FINGERPRINT_EXPERIMENT_GEOMETRY
        geometry::Map coordinates;
        if (!fingerprint::extractFeatures(iType,image,descriptor,&coordinates)) {
            return report(2,"Unsupported iType",errorCode,errorMessage);
        }
        *outputSize=fingerprint::encodeSpatial(descriptor,coordinates,output);
#else
        if (!fingerprint::extractFeatures(iType, image, descriptor)) {
            return report(2, "Unsupported iType", errorCode, errorMessage);
        }
#if FINGERPRINT_SENSOR_FUSION
        *outputSize = fingerprint::encodeSensorTemplate(descriptor, iType, output);
#else
        *outputSize = fingerprint::encodeTemplate(descriptor, output);
#endif
#endif
        return report(0, "", errorCode, errorMessage);
    } catch (const std::exception& error) {
        return report(3, error.what(), errorCode, errorMessage);
    } catch (...) {
        return report(3, "Feature extraction failed", errorCode, errorMessage);
    }
}

} // namespace

int __cdecl KISA_Enroll(int iType, unsigned char* image, unsigned char* enroll,
                       int* enrollSize, int* errorCode, char errorMessage[256])
{
    return extract(iType, image, enroll, enrollSize, errorCode, errorMessage);
}

int __cdecl KISA_Attempt(int iType, unsigned char* image, unsigned char* attempt,
                        int* attemptSize, int* errorCode, char errorMessage[256])
{
    return extract(iType, image, attempt, attemptSize, errorCode, errorMessage);
}

static int __cdecl compareBase(unsigned char* enroll, unsigned char* attempt,
                        double* score, int* errorCode, char errorMessage[256])
{
    if (score) {
        *score = 0.0;
    }
    if (!enroll || !attempt || !score) {
        return report(1, "Missing template or score output", errorCode, errorMessage);
    }

    fingerprint::Features enrolled{};
    fingerprint::Features probe{};
#if FINGERPRINT_EXPERIMENT_GEOMETRY
    try {
        geometry::Map galleryMap,probeMap;
        if(!fingerprint::decodeSpatial(enroll,fingerprint::kSpatialMax,enrolled,&galleryMap) ||
           !fingerprint::decodeSpatial(attempt,fingerprint::kSpatialMax,probe,&probeMap))
            return report(4,"Invalid or incompatible fingerprint template",errorCode,errorMessage);
        double similarity=fingerprint::compareFeatures(enrolled,probe);
        auto geo=geometry::match(galleryMap,probeMap);
        if(geo.valid)similarity=.85*similarity+.15*geo.score;
        *score=std::round(similarity*1000.)/1000.;
        return report(0,"",errorCode,errorMessage);
    }catch(const std::exception& error){
        return report(4,error.what(),errorCode,errorMessage);
    }catch(...){
        return report(4,"Minutia matching failed",errorCode,errorMessage);
    }
#else
#if FINGERPRINT_SENSOR_FUSION
    int gallerySensor = 0, probeSensor = 0;
    if (!fingerprint::decodeSensorTemplate(enroll, enrolled, gallerySensor) ||
        !fingerprint::decodeSensorTemplate(attempt, probe, probeSensor))
        return report(4, "Invalid or incompatible fingerprint template", errorCode, errorMessage);
    double weight = gallerySensor == 1 && probeSensor == 1 ? .5 : fingerprint::kTextureWeight;
#if FINGERPRINT_CONFIGURED_FUSION
    if (gallerySensor==probeSensor && gallerySensor>=1 && gallerySensor<=3) {
        const auto rule=fvcFusion[gallerySensor-1];
        weight=rule.center;
        if (rule.shift!=0) {
            const double q=(branchConcentration(enrolled)+branchConcentration(probe))/2;
            weight=std::clamp(weight+(q>=rule.cutoff ? rule.shift : -rule.shift),0.,1.);
        }
    }
#endif
#if FINGERPRINT_SENSOR_ADAPTER
    if (gallerySensor == probeSensor)
        adaptSensorPair(gallerySensor, enrolled, probe);
#endif
    const double similarity = fingerprint::fuseBranchScores(fingerprint::compareBranches(enrolled, probe), weight);
#else
    if (!fingerprint::decodeTemplate(enroll, enrolled) || !fingerprint::decodeTemplate(attempt, probe)) {
        return report(4, "Invalid or incompatible fingerprint template", errorCode, errorMessage);
    }
    const double similarity = fingerprint::compareFeatures(enrolled, probe);
#endif
    *score = std::round(similarity * 1000.0) / 1000.0;
    return report(0, "", errorCode, errorMessage);
#endif
}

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

#include "branch_training.h"
#include "feature/sensor_template.h"
#include "matching/fingerprint_matcher.h"
#include "sha256.h"
#include <array>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <tuple>

namespace released {
#include DIST_MATRIX
}
namespace former {
#include PRIOR_MATRIX
}
namespace fs=std::filesystem;
using namespace studytorch;
using fingerprint::Features;
using Matrix=float[2][4096];
const std::array<std::string,3> modes{"clean","g40","mixed"};
struct Weights { Matrix down{}, up{}; };
struct Frame {
    std::array<Features,4> view{}; // raw, repaired, reflected raw, reflected repaired
    std::array<bool,2> dual{};
};

Frame decode(const fs::path& path,const std::string& expected){
    if(checksum::file(path)!=expected) throw std::runtime_error("Changed training template");
    auto bytes=deepprint::readFile(path);
    if(bytes.size()<8 || std::memcmp(bytes.data(),"DPMR\1\3",6)) throw std::runtime_error("Invalid DPMR");
    Frame frame;
    size_t pos=8;
    for(int side=0;side<2;side++){
        const int count=bytes[6+side];
        if((count!=1 && count!=2) || pos+8+count*fingerprint::kTemplateSize>bytes.size() ||
           std::memcmp(bytes.data()+pos,"DPRC\1\3",6) || bytes[pos+6]!=count || bytes[pos+7])
            throw std::runtime_error("Invalid repair envelope");
        pos+=8;
        for(int r=0;r<count;r++){
            int sensor=0;
            if(!fingerprint::decodeSensorTemplate(reinterpret_cast<const unsigned char*>(bytes.data()+pos),
                                                  frame.view[2*side+r],sensor) || sensor!=3)
                throw std::runtime_error("Invalid sensor frame");
            pos+=fingerprint::kTemplateSize;
        }
        frame.dual[side]=count==2;
        if(count==1) frame.view[side*2+1]=frame.view[side*2];
    }
    if(pos!=bytes.size()) throw std::runtime_error("Trailing frame");
    return frame;
}
Features adapted(Features f,const Weights& w){
    for(int b=0;b<2;b++){
        auto values=f.data()+b*256;
        float projected[16]{};
        for(int r=0;r<16;r++) for(int i=0;i<256;i++) projected[r]+=w.down[b][r*256+i]*values[i];
        for(int i=0;i<256;i++) for(int r=0;r<16;r++) values[i]+=w.up[b][i*16+r]*projected[r];
    }
    return f;
}
Weights current(const research::Tail& tail){
    Weights w;
    const std::array<std::string,2> names{"texture.6","minutia_embedding._4_linear"};
    for(int b=0;b<2;b++){
        const auto down=tail.updates().at(names[b]+".down").values(), up=tail.updates().at(names[b]+".up").values();
        if(down.size()!=4096 || up.size()!=4096) throw std::runtime_error("Adapter shape");
        std::copy(down.begin(),down.end(),w.down[b]); std::copy(up.begin(),up.end(),w.up[b]);
    }
    return w;
}
struct Decision { int score; std::array<int,2> views; float reflectedWeight; bool clipped; };
Decision forward(const Frame& a,const Frame& b,const Weights& w){
    std::array<Features,4> x,y;
    for(int i=0;i<4;i++){x[i]=adapted(a.view[i],w); y[i]=adapted(b.view[i],w);}
    auto score=[&](int i,int j){return int(std::lround(1000*fingerprint::fuseBranchScores(fingerprint::compareBranches(x[i],y[j]),.22)));};
    std::array<int,2> parts,views;
    for(int side=0;side<2;side++){
        const int raw=side*2, repaired=raw+1, base=score(raw,raw);
        views[side]=raw; parts[side]=base;
        if(!a.dual[side] && !b.dual[side]) continue;
        const int full=score(repaired,repaired);
        if(full<=base || (a.dual[side] && b.dual[side] && score(repaired,raw)>base && score(raw,repaired)>base)){
            views[side]=repaired; parts[side]=full;
        }
    }
    const int delta=int(std::floor((parts[1]-parts[0])/4.0+7+.5));
    const int result=parts[0]+std::clamp(delta,-30,30);
    return {std::clamp(result,0,1000),views,delta>=-30 && delta<=30 ? .25f : 0.f,result<0 || result>1000};
}
struct Pair { int a,b,dist,prior; };
struct Data {
    std::array<std::array<Frame,80>,3> frames;
    std::array<std::vector<Pair>,3> pairs;
};
std::istringstream csvRow(std::istream& in){
    std::string line;
    if(!std::getline(in,line)) throw std::runtime_error("Missing CSV row");
    std::replace(line.begin(),line.end(),',',' ');
    return std::istringstream(line);
}
void load(Data& data,const fs::path& work,const fs::path& report){
    std::ifstream frames(report/"training-templates.csv"), pairs(report/"native-training-pairs.csv");
    std::string header; std::getline(frames,header); std::getline(pairs,header);
    for(int m=0;m<3;m++){
        for(int i=0;i<80;i++){
            std::string mode,img,sha; int finger,shot;
            auto row=csvRow(frames);
            if(!(row>>mode>>finger>>shot>>img>>sha) || mode!=modes[m] || finger!=101+i/8 || shot!=1+i%8)
                throw std::runtime_error("Template order");
            data.frames[m][i]=decode(work/"frames"/(img+".bin"),sha);
        }
        for(int i=0;i<80;i++) for(int j=i+1;j<(i/8+1)*8;j++){
            std::string mode; Pair p; auto row=csvRow(pairs);
            if(!(row>>mode>>p.a>>p.b>>p.dist>>p.prior) || mode!=modes[m] || p.a!=i || p.b!=j)
                throw std::runtime_error("Pair order");
            data.pairs[m].push_back(p);
        }
    }
}
void verify(const Data& data,const fs::path& report){
    std::ofstream out(report/"forward-parity.csv");
    out.exceptions(std::ios::badbit|std::ios::failbit);
    out<<"condition,a,b,dist_native,dist_forward,prior_native,prior_forward\n";
    Weights dist,prior;
    std::memcpy(dist.down,released::fingerprint::sensorAdapter_down,sizeof(Matrix));
    std::memcpy(dist.up,released::fingerprint::sensorAdapter_up,sizeof(Matrix));
    std::memcpy(prior.down,former::fingerprint::sensorAdapter_down,sizeof(Matrix));
    std::memcpy(prior.up,former::fingerprint::sensorAdapter_up,sizeof(Matrix));
    int mismatches=0;
    for(int m=0;m<3;m++) for(auto p:data.pairs[m]){
        auto& a=data.frames[m][p.a]; auto& b=data.frames[m][p.b];
        const int d=forward(a,b,dist).score, f=forward(a,b,prior).score;
        out<<modes[m]<<','<<p.a<<','<<p.b<<','<<p.dist<<','<<d<<','<<p.prior<<','<<f<<'\n';
        mismatches+=(d!=p.dist)+(f!=p.prior);
    }
    if(mismatches) throw std::runtime_error("Control forward mismatch: "+std::to_string(mismatches));
}
void selectPairs(Data& data){
    for(auto& pairs:data.pairs){
        pairs.erase(std::remove_if(pairs.begin(),pairs.end(),[](Pair p){return p.dist<855;}),pairs.end());
        if(pairs.empty()) throw std::runtime_error("No accepted training pairs");
        std::sort(pairs.begin(),pairs.end(),[](Pair x,Pair y){return std::tie(x.dist,x.a,x.b)<std::tie(y.dist,y.a,y.b);});
    }
}
Tensor guardLoss(const Data& data,const research::Tail& tail,int step,std::ostream& trace){
    const auto w=current(tail);
    std::vector<Tensor> penalties;
    for(int m=0;m<3;m++){
        auto p=data.pairs[m][step%data.pairs[m].size()];
        const auto& a=data.frames[m][p.a]; const auto& b=data.frames[m][p.b];
        const auto decision=forward(a,b,w);
        std::vector<float> flat;
        for(int view:decision.views){
            flat.insert(flat.end(),a.view[view].begin(),a.view[view].end());
            flat.insert(flat.end(),b.view[view].begin(),b.view[view].end());
        }
        research::Inputs input{}; input.embed=tensor(flat,{4,512});
        const auto y=tail.predict(input,1.);
        const auto original=similarity(y.slice(0,0,1),y.slice(0,1,2),.22f);
        const auto reflection=similarity(y.slice(0,2,3),y.slice(0,3,4),.22f);
        auto tangent=original*(1-decision.reflectedWeight)+reflection*decision.reflectedWeight;
        if(decision.clipped) tangent=tangent*0.f;
        // Exact DLL forward, with the derivative of the selected repair/cosine path.
        // Integer rounding uses the straight-through derivative; saturated clamps stop its gradient.
        const auto s=number(decision.score/1000.f)+(tangent-tangent.snapshot());
        penalties.push_back(relu(number(.856f)-s));
        trace<<step+1<<','<<modes[m]<<','<<101+p.a/8<<','<<1+p.a%8<<','<<1+p.b%8<<','
             <<p.dist<<','<<decision.score<<','<<(decision.score<856)<<','<<std::max(0,856-decision.score)/1000.<<'\n';
    }
    return mean(cat(penalties,0));
}
int main(int argc,char** argv) try {
    if(argc!=6) throw std::runtime_error("guard parity|zero|candidate WORK REPORT MODEL BANKS");
    const std::string mode=argv[1]; const fs::path work=argv[2],report=argv[3];
    auto data=std::make_unique<Data>();
    load(*data,work,report);
    if(mode=="parity"){verify(*data,report);return 0;}
    if(mode!="zero" && mode!="candidate") throw std::runtime_error("Unknown mode");
    selectPairs(*data);
    fs::create_directories(work/mode);
    std::ofstream log(work/mode/"hinge.csv");
    log.exceptions(std::ios::badbit|std::ios::failbit);
    log<<"step,condition,finger,shot_a,shot_b,dist_score,training_score,active,hinge\n";
    trainMixedBranches(argv[4],argv[5],work/mode,.001,.0013,[&](const research::Tail& tail,int step){
        return guardLoss(*data,tail,step,log)*(mode=="zero"?0.f:1.f);
    });
    return 0;
} catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}

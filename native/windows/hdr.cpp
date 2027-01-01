// Windows Graphics Capture FP16 scRGB -> BT.2100 PQ RGB (PNG cICP 9/16/0/1).
// SDR previews and JPEGs use the inverse transform and a highlight shoulder.
#include <DirectXPackedVector.h>
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace {
constexpr double m1=2610.0/16384, m2=2523.0/32;
constexpr double c1=3424.0/4096, c2=2413.0/128, c3=2392.0/128;
constexpr float maxLinear=10000.f/80.f; // Windows scRGB 1.0 represents 80 cd/m².

double pq(double light) {
    double t=std::pow(light,m1);
    return std::pow((c1+c2*t)/(1+c3*t),m2);
}

// Sample densely near black. The table avoids six powers per pixel at 4K/8K.
struct Encode {
    float code[65537];
    Encode() {
        for(int i=0;i<=65536;i++) {
            double x=i/65536.0;
            code[i]=float(65535*pq(x*x));
        }
    }
    uint16_t operator()(float v) const {
        if(!(v>0))return 0;
        if(v>=maxLinear)return 65535;
        float x=std::sqrt(v/maxLinear)*65536.f;
        if(x<16)return uint16_t(65535*pq(v/maxLinear)+0.5);
        int i=std::min(int(x),65535);
        return uint16_t(code[i]+(x-i)*(code[i+1]-code[i])+0.5f);
    }
};

struct Decode {
    float linear[65536];
    uint8_t srgb[65536];
    Decode() {
        for(int i=0;i<=65535;i++) {
            double x=i/65535.0;
            double t=std::pow(x,1/m2);
            linear[i]=float(10000*std::pow(std::max(t-c1,0.0)/(c2-c3*t),1/m1));
            double value=x<=0.0031308 ? 12.92*x : 1.055*std::pow(x,1/2.4)-0.055;
            srgb[i]=uint8_t(255*value+0.5);
        }
    }
    uint8_t channel(float x) const {
        return srgb[int(65535*std::clamp(x,0.f,1.f)+0.5f)];
    }
    void rgb(const uint16_t* source, float& r, float& g, float& b) const {
        float x=linear[source[0]], y=linear[source[1]], z=linear[source[2]];
        r=1.660491f*x-0.587641f*y-0.072850f*z;
        g=-0.124550f*x+1.132900f*y-0.008350f*z;
        b=-0.018151f*x-0.100579f*y+1.118730f*z;
    }
};

const Decode& decoder() {
    static const Decode table;
    return table;
}
}

// One batch of tightly packed RGBA half-floats. Output is rows of 1+6*width
// bytes with PNG Sub filtering applied to the big-endian samples.
extern "C" __declspec(dllexport) int gs_hdr_rows(const uint16_t* source, uint8_t* dest,
                                                 int width, int count) {
    using DirectX::PackedVector::XMConvertHalfToFloat;
    static const Encode encode;
    for(int y=0;y<count;y++) {
        uint8_t prev[6]={};
        *dest++=1;
        for(int x=0;x<width;x++,source+=4) {
            float r=XMConvertHalfToFloat(source[0]);
            float g=XMConvertHalfToFloat(source[1]);
            float b=XMConvertHalfToFloat(source[2]);
            if(!std::isfinite(r)||!std::isfinite(g)||!std::isfinite(b))return 0;
            // Keep negative scRGB components until after the gamut conversion.
            uint16_t rgb[]={
                encode(0.6274039f*r+0.3292830f*g+0.0433131f*b),
                encode(0.0690973f*r+0.9195404f*g+0.0113623f*b),
                encode(0.0163914f*r+0.0880133f*g+0.8955953f*b)
            };
            for(int k=0;k<3;k++) {
                uint8_t hi=uint8_t(rgb[k]>>8), lo=uint8_t(rgb[k]);
                *dest++=uint8_t(hi-prev[2*k]);
                *dest++=uint8_t(lo-prev[2*k+1]);
                prev[2*k]=hi;
                prev[2*k+1]=lo;
            }
        }
    }
    return 1;
}

// Convert native-endian Qt RGBA64 samples to sRGB RGBX8888. Scale all
// channels together to preserve hue, with 203-nit diffuse white.
extern "C" __declspec(dllexport) void gs_hdr_sdr(const uint16_t* source, uint8_t* dest,
                                                 size_t pixels) {
    const auto& decode=decoder();
    for(size_t i=0;i<pixels;i++,source+=4,dest+=4) {
        float r,g,b;
        decode.rgb(source,r,g,b);
        float peak=std::max({r,g,b})/203.f;
        float scale=1/203.f;
        if(peak>0.6f)scale*=(1-0.16f/(peak-0.2f))/peak;
        dest[0]=decode.channel(r*scale);
        dest[1]=decode.channel(g*scale);
        dest[2]=decode.channel(b*scale);
        dest[3]=255;
    }
}

// Reuse the viewer's decoded PQ buffer for the linear scRGB display surface.
// Negative wide-gamut components and highlights above SDR white are retained.
extern "C" __declspec(dllexport) void gs_hdr_linear(uint16_t* data, size_t pixels) {
    using DirectX::PackedVector::XMConvertFloatToHalf;
    const auto& decode=decoder();
    for(size_t i=0;i<pixels;i++,data+=4) {
        float r,g,b;
        decode.rgb(data,r,g,b);
        data[0]=XMConvertFloatToHalf(r/80.f);
        data[1]=XMConvertFloatToHalf(g/80.f);
        data[2]=XMConvertFloatToHalf(b/80.f);
        data[3]=XMConvertFloatToHalf(1.f);
    }
}

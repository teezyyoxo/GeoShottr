// The SimConnect handle and dispatcher belong to one worker. Capture runs separately.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <SimConnect.h>
#include <cmath>
#include <cstring>
#include <d3d11.h>
#include <dxgi1_6.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>

#define API extern "C" __declspec(dllexport)
namespace {
HANDLE conn{};
enum { Position=1, Sample, Start, Stop, Loaded, Down, Up, Group, Inputs, Running, Aircraft, Identity, Model, ModelSample, NativeShot };
bool shotMapped=false;
bool live=false, held=false, armed=false, triggered=false;
bool failed=false,reset=false;
struct Triple { double lat, lon, feet; };
Triple sample;
struct AircraftInfo { char tail[32],flight[32]; int ground; };
AircraftInfo aircraft{};
ULONGLONG updated=0;
char model[128]{};
ULONGLONG modelUpdated=0;
bool received=false;

bool focused(HWND hwnd, bool only2024=false) {
    DWORD pid{};
    if (!hwnd || IsIconic(hwnd) || hwnd!=GetForegroundWindow()) return false;
    GetWindowThreadProcessId(hwnd,&pid);
    HANDLE p=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid);
    if (!p) return false;
    WCHAR path[MAX_PATH]; DWORD n=MAX_PATH;
    bool ok=QueryFullProcessImageNameW(p,0,path,&n);
    CloseHandle(p);
    if(!ok) return false;
    auto file=wcsrchr(path,L'\\');
    return file && ((!only2024 && !_wcsicmp(file+1,L"FlightSimulator.exe")) || !_wcsicmp(file+1,L"FlightSimulator2024.exe"));
}
void CALLBACK dispatch(SIMCONNECT_RECV* info,DWORD length,void*) {
    switch(info->dwID) {
    case SIMCONNECT_RECV_ID_QUIT: failed=true;break;
    case SIMCONNECT_RECV_ID_SYSTEM_STATE:
        live=reinterpret_cast<SIMCONNECT_RECV_SYSTEM_STATE*>(info)->dwInteger!=0;break;
    case SIMCONNECT_RECV_ID_EVENT_FILENAME:
        updated=modelUpdated=0;reset=true;received=false;triggered=false;break;
    case SIMCONNECT_RECV_ID_EVENT: {
        auto event=reinterpret_cast<SIMCONNECT_RECV_EVENT*>(info)->uEventID;
        if(event==Start)live=true;
        if(event==Stop){updated=modelUpdated=0;live=false;received=held=triggered=false;reset=true;}
        if(event==Down) {
            if(armed && live && !held && focused(GetForegroundWindow())) triggered=true;
            held=true;
        }
        if(event==Up)held=false;
        break;
    }
    case SIMCONNECT_RECV_ID_SIMOBJECT_DATA:{
        auto msg=reinterpret_cast<SIMCONNECT_RECV_SIMOBJECT_DATA*>(info);
        if(live && msg->dwRequestID==ModelSample && msg->dwDefineCount==1 &&
           reinterpret_cast<BYTE*>(&msg->dwData)+sizeof(model)<=reinterpret_cast<BYTE*>(info)+length) {
            memcpy(model,&msg->dwData,sizeof(model));
            model[sizeof(model)-1]=0;
            modelUpdated=GetTickCount64();
        }
        if(live && msg->dwRequestID==Identity && msg->dwDefineCount==3 &&
           reinterpret_cast<BYTE*>(&msg->dwData)+sizeof(aircraft)<=reinterpret_cast<BYTE*>(info)+length) {
            memcpy(&aircraft,&msg->dwData,sizeof(aircraft));updated=GetTickCount64();
        }
        if(live && msg->dwRequestID==Sample && msg->dwDefineCount==3 &&
           reinterpret_cast<BYTE*>(&msg->dwData)+sizeof(sample)<=reinterpret_cast<BYTE*>(info)+length) {
            memcpy(&sample,&msg->dwData,sizeof(sample));received=true;
        }
        break;
    }
    }
}
}
API int gs_aircraft(AircraftInfo* out){
    if(!updated || GetTickCount64()-updated>3000) return 0;
    *out=aircraft; return 1;
}
API const char* gs_model(){
    return modelUpdated && GetTickCount64()-modelUpdated<=3000 ? model : "";
}
API void gs_close(){
    shotMapped=false;
    updated=modelUpdated=0;
    if(conn) SimConnect_Close(conn);
    conn=nullptr;
    live=held=armed=triggered=failed=reset=received=false;
}
API int gs_open(const char* chord){
    gs_close();
    if(FAILED(SimConnect_Open(&conn,"GeoShottr",nullptr,0,nullptr,0)))return 0;
    if(FAILED(SimConnect_AddToDataDefinition(conn,Position,"PLANE LATITUDE","degrees")) ||
       FAILED(SimConnect_AddToDataDefinition(conn,Position,"PLANE LONGITUDE","degrees")) ||
       FAILED(SimConnect_AddToDataDefinition(conn,Position,"PLANE ALTITUDE","feet"))){
        gs_close();return -1;
    }
    // Optional identity must never interfere with the GPS stream.
    if(SUCCEEDED(SimConnect_AddToDataDefinition(conn,Aircraft,"ATC ID","NULL",SIMCONNECT_DATATYPE_STRING32)) &&
       SUCCEEDED(SimConnect_AddToDataDefinition(conn,Aircraft,"ATC FLIGHT NUMBER","NULL",SIMCONNECT_DATATYPE_STRING32)) &&
       SUCCEEDED(SimConnect_AddToDataDefinition(conn,Aircraft,"SIM ON GROUND","Bool",SIMCONNECT_DATATYPE_INT32)))
        SimConnect_RequestDataOnSimObject(conn,Identity,Aircraft,SIMCONNECT_OBJECT_ID_USER,SIMCONNECT_PERIOD_SECOND);
    // A missing model must not invalidate the registration or the position.
    if(SUCCEEDED(SimConnect_AddToDataDefinition(conn,Model,"ATC MODEL","NULL",SIMCONNECT_DATATYPE_STRING128)))
        SimConnect_RequestDataOnSimObject(conn,ModelSample,Model,SIMCONNECT_OBJECT_ID_USER,SIMCONNECT_PERIOD_SECOND);
    SimConnect_SubscribeToSystemEvent(conn,Start,"SimStart");
    SimConnect_SubscribeToSystemEvent(conn,Stop,"SimStop");
    SimConnect_SubscribeToSystemEvent(conn,Loaded,"FlightLoaded");
    SimConnect_RequestSystemState(conn,Running,"Sim");
    if(chord && *chord) {
        SimConnect_MapClientEventToSimEvent(conn,Down);
        SimConnect_MapClientEventToSimEvent(conn,Up);
        SimConnect_AddClientEventToNotificationGroup(conn,Group,Down,FALSE);
        SimConnect_AddClientEventToNotificationGroup(conn,Group,Up,FALSE);
        SimConnect_SetNotificationGroupPriority(conn,Group,SIMCONNECT_GROUP_PRIORITY_STANDARD);
        if(FAILED(SimConnect_MapInputEventToClientEvent_EX1(conn,Inputs,chord,Down,0,Up,0,FALSE)))return -2;
        SimConnect_SetInputGroupState(conn,Inputs,SIMCONNECT_STATE_OFF);
    }
    return 1;
}
API int gs_poll(int enable,int request, Triple* result) {
    if(!conn)return -1;
    bool canArm=enable && live && focused(GetForegroundWindow());
    if(canArm!=armed) {
        armed=canArm;held=triggered=false;
        SimConnect_SetInputGroupState(conn,Inputs,armed?SIMCONNECT_STATE_ON:SIMCONNECT_STATE_OFF);
    }
    if(FAILED(SimConnect_CallDispatch(conn,dispatch,nullptr))||failed)return -1;
    if(live && request && FAILED(SimConnect_RequestDataOnSimObject(conn,Sample,Position,
        SIMCONNECT_OBJECT_ID_USER,SIMCONNECT_PERIOD_ONCE)))return -1;
    int flags=(received?1:0)|(triggered?2:0)|(reset?4:0);
    if(received)*result=sample;
    received=triggered=reset=false;
    return flags;
}
API int gs_focused(){return focused(GetForegroundWindow());}

// Called only from the SimConnect dispatcher thread. This event takes no
// resolution or UI parameters. Success means sent, not that a file was saved.
API int gs_native_shot(){
    if(!conn || !live || !focused(GetForegroundWindow(),true))return 0;
    if(!shotMapped){
        if(FAILED(SimConnect_MapClientEventToSimEvent(conn,NativeShot,"CAPTURE_SCREENSHOT")))return -1;
        shotMapped=true;
    }
    return SUCCEEDED(SimConnect_TransmitClientEvent(conn,SIMCONNECT_OBJECT_ID_USER,NativeShot,0,
        SIMCONNECT_GROUP_PRIORITY_HIGHEST,SIMCONNECT_EVENT_FLAG_GROUPID_IS_PRIORITY)) ? 1 : -2;
}

// AdvancedColorEnabled can also mean wide-gamut SDR. Inspect the active output
// color space, including displays attached to a secondary GPU.
enum FrameKind { Unknown=0, SdrBgra8=1, HdrScRgb16=2 };
static FrameKind displayMode(IDXGIFactory1* factory,HMONITOR monitor) {
    for(UINT i=0;;++i) {
        winrt::com_ptr<IDXGIAdapter1> adapter;
        if(FAILED(factory->EnumAdapters1(i,adapter.put())))return Unknown;
        for(UINT j=0;;++j) {
            winrt::com_ptr<IDXGIOutput> output;
            if(FAILED(adapter->EnumOutputs(j,output.put())))break;
            auto extended=output.try_as<IDXGIOutput6>();
            DXGI_OUTPUT_DESC1 desc{};
            if(!extended || FAILED(extended->GetDesc1(&desc)) ||
               !desc.AttachedToDesktop || desc.Monitor!=monitor)continue;
            switch(desc.ColorSpace) {
            case DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709:return SdrBgra8;
            case DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020:return HdrScRgb16;
            default:return Unknown;
            }
        }
    }
}
API int gs_hdr_display(HWND hwnd) {
    winrt::com_ptr<IDXGIFactory1> factory;
    return IsWindow(hwnd) && SUCCEEDED(CreateDXGIFactory1(IID_PPV_ARGS(factory.put()))) &&
           displayMode(factory.get(), MonitorFromWindow(hwnd, MONITOR_DEFAULTTONULL))==HdrScRgb16;
}

API void gs_free(unsigned char* pixels){delete[] pixels;}
API int gs_capture(unsigned char** dest,int* width,int* height,long long* stamp) {
    using namespace winrt;
    using namespace winrt::Windows::Graphics::Capture;
    using namespace winrt::Windows::Graphics::DirectX;
    HWND hwnd=GetForegroundWindow();
    if(!focused(hwnd))return -1;
    try{
        init_apartment(apartment_type::multi_threaded);
        struct Uninit{~Uninit(){uninit_apartment();}} uninit;
        if(!GraphicsCaptureSession::IsSupported())return -3;
        com_ptr<IDXGIFactory1> outputs;
        if(FAILED(CreateDXGIFactory1(IID_PPV_ARGS(outputs.put()))))return -2;
        auto monitor=MonitorFromWindow(hwnd,MONITOR_DEFAULTTONULL);
        auto kind=displayMode(outputs.get(),monitor);
        if(kind==Unknown)return -2;
        bool hdr=kind==HdrScRgb16;
        auto factory=get_activation_factory<GraphicsCaptureItem,IGraphicsCaptureItemInterop>();
        GraphicsCaptureItem target{nullptr};
        check_hresult(factory->CreateForWindow(hwnd,guid_of<GraphicsCaptureItem>(),put_abi(target)));
        com_ptr<ID3D11Device> dev;
        com_ptr<ID3D11DeviceContext> ctx;
        check_hresult(D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_HARDWARE,nullptr,D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            nullptr,0,D3D11_SDK_VERSION,dev.put(),nullptr,ctx.put()));
        com_ptr<::IInspectable> raw;
        check_hresult(CreateDirect3D11DeviceFromDXGIDevice(dev.as<IDXGIDevice>().get(),raw.put()));
        auto size=target.Size();
        auto pool=Direct3D11CaptureFramePool::CreateFreeThreaded(raw.as<Direct3D11::IDirect3DDevice>(),
            hdr ? DirectXPixelFormat::R16G16B16A16Float : DirectXPixelFormat::B8G8R8A8UIntNormalized,1,size);
        auto session=pool.CreateCaptureSession(target);
        session.IsCursorCaptureEnabled(false);
        session.StartCapture();
        Direct3D11CaptureFrame frame{nullptr};
        for(int i=0;i<240 && !frame;i++){ Sleep(5); frame=pool.TryGetNextFrame(); }
        if(!frame || !focused(hwnd)) {session.Close();pool.Close();return -4;}
        if(!outputs->IsCurrent() || MonitorFromWindow(hwnd,MONITOR_DEFAULTTONULL)!=monitor)return -2;
        auto actual=frame.ContentSize();
        auto access=frame.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        com_ptr<ID3D11Texture2D> texture;
        check_hresult(access->GetInterface(__uuidof(ID3D11Texture2D),texture.put_void()));
        D3D11_TEXTURE2D_DESC desc{};
        texture->GetDesc(&desc);
        if(desc.Format!=(hdr ? DXGI_FORMAT_R16G16B16A16_FLOAT : DXGI_FORMAT_B8G8R8A8_UNORM))return -6;
        if(actual.Width<=0 || actual.Height<=0 || actual.Width!=int(desc.Width) || actual.Height!=int(desc.Height))return -5;
        *stamp=frame.SystemRelativeTime().count();
        desc.Usage=D3D11_USAGE_STAGING;desc.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
        desc.BindFlags=desc.MiscFlags=0;
        com_ptr<ID3D11Texture2D> staging;
        check_hresult(dev->CreateTexture2D(&desc,nullptr,staging.put()));
        ctx->CopyResource(staging.get(),texture.get());
        D3D11_MAPPED_SUBRESOURCE map{};
        check_hresult(ctx->Map(staging.get(),0,D3D11_MAP_READ,0,&map));
        size_t stride=desc.Width*(hdr ? 8u : 4u);
        auto pixels=std::make_unique<unsigned char[]>(stride*desc.Height);
        for(UINT y=0;y<desc.Height;y++)memcpy(pixels.get()+y*stride,static_cast<BYTE*>(map.pData)+y*map.RowPitch,stride);
        ctx->Unmap(staging.get(),0);
        frame.Close();session.Close();pool.Close();
        *width=desc.Width;*height=desc.Height;*dest=pixels.release();return kind;
    }catch(...){return -3;}
}

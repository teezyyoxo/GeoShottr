// All XPLM calls run on the simulator thread. UDP is local and nonblocking.
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
using Sock=SOCKET;
#define CLOSE closesocket
#else
#include <arpa/inet.h>
#include <unistd.h>
#include <fcntl.h>
using Sock=int;
#define CLOSE close
#define INVALID_SOCKET -1
#endif
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <chrono>
#include <locale>
#include <sstream>
#include "XPLMPlugin.h"
#include "XPLMUtilities.h"
#include "XPLMDataAccess.h"
#include "XPLMProcessing.h"
#include "XPLMMenus.h"
#include "XPLMDisplay.h"
#include "XPLMGraphics.h"

namespace {
Sock client=INVALID_SOCKET;
XPLMWindowID window{};
XPLMMenuID menu{};
int parentItem=-1;
XPLMDataRef lat,lon,alt,tail,ground;
XPLMCommandRef screenshot,commands[3];
char root[4096]{};
int state=0,feet=1,waitSeconds=3;
unsigned sequence=0;
double lastReply=-100,deadline=0,lastSent=-1;
std::string last="Start GeoShottr on the desktop",format;
bool modern=false,active=false;
float amber[]={1,.72f,.42f},white[]={.95f,.97f,1},mint[]={.56f,.92f,.77f};
double now(){return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();}
void sendStatus(const char* cmd){
    if(client==INVALID_SOCKET || !lat || !lon || !alt)return;
    std::ostringstream msg;
    msg.imbue(std::locale::classic());
    msg.precision(14);
    const auto sent=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count();
    char registration[41]{};
    if(tail) XPLMGetDatab(tail,registration,0,40);
    // Keep the installation path as the last field, including spaces.
    for(char &ch:registration) if(ch==' ') ch='_';
    msg<<"GS3 "<<++sequence<<" "<<sent<<" "<<cmd<<" "<<XPLMGetDatad(lat)<<" "<<XPLMGetDatad(lon)
       <<" "<<XPLMGetDatad(alt)<<" "<<(ground?XPLMGetDatai(ground):-1)
       <<" "<<(registration[0]?registration:"-")<<" "<<root;
    const auto bytes=msg.str();
    send(client,bytes.data(),int(bytes.size()),0);
    lastSent=now();
}
void act(int id){
    if(id==0)XPLMSetWindowIsVisible(window,!XPLMGetWindowIsVisible(window));
    else if(id==1 && state==1 && !deadline && screenshot){
        XPLMSetWindowIsVisible(window,0);
        deadline=now()+(waitSeconds?3:.25);
    }else if(id==2 && state)sendStatus(state==1?"pause":"resume");
}
int command(XPLMCommandRef,XPLMCommandPhase phase,void* ref){
    if(active && phase==xplm_CommandBegin)act(int(intptr_t(ref)));
    return 0;
}
void clicked(void*,void* ref){if(active)act(int(intptr_t(ref)));}
float loop(float,float,int,void*){
    const double t=now();
    if(t-lastSent>.20)sendStatus("ping");
    for(int i=0;i<8;i++){
        char bytes[512];
        int n=int(recv(client,bytes,sizeof(bytes)-1,0));
        if(n<=0)break;
        bytes[n]=0;
        unsigned ack; int mode,unit;
        std::string proto,fmt;
        std::istringstream input(bytes);
        if((input>>proto>>ack>>mode>>fmt>>unit) && proto=="GS2" && ack<=sequence && sequence-ack<10){
            lastReply=t;state=mode;feet=unit;format=fmt;
            std::getline(input>>std::ws,last);
            if(!state)last="Add this Output folder in GeoShottr";
        }
    }
    if(t-lastReply>2){state=0;last="Start GeoShottr on the desktop";}
    if(state!=1)deadline=0;
    if(deadline && t>=deadline){
        deadline=0;
        sendStatus("shot");
        XPLMCommandOnce(screenshot);
    }
    return .05f;
}
void draw(XPLMWindowID id,void*){
    int l,t,r,b;XPLMGetWindowGeometry(id,&l,&t,&r,&b);
    if(!modern)XPLMDrawTranslucentDarkBox(l,t,r,b);
    auto text=[&](int y,const std::string& value,float* tint){
        XPLMDrawString(tint,l+16,t-y,const_cast<char*>(value.c_str()),nullptr,xplmFont_Proportional);
    };
    text(28,state==1?"GeoShottr    /    Ready":state==2?"GeoShottr    /    Paused":"GeoShottr    /    Offline",mint);
    char info[150]{};
    if(lat && lon && alt)std::snprintf(info,sizeof(info),"%.5f, %.5f    %.0f %s",XPLMGetDatad(lat),
        XPLMGetDatad(lon),XPLMGetDatad(alt)*(feet?1/.3048:1),feet?"ft":"m");
    text(58,info,white);
    text(92,screenshot?"[  Take screenshot  ]    "+format:"Screenshot unavailable",amber);
    text(126,waitSeconds?"[  Delay    3 s  ]":"[  Delay    off  ]",white);
    text(160,state==2?"[  Resume tagging  ]":"[  Pause tagging  ]",white);
    text(192,last,white);
    text(224,"Close",amber);
}
int mouse(XPLMWindowID id,int x,int y,XPLMMouseStatus phase,void*){
    if(phase!=xplm_MouseDown)return 1;
    int l,t,r,b;XPLMGetWindowGeometry(id,&l,&t,&r,&b);
    if(x<l+6 || x>r-6)return 0;
    int row=t-y;
    if(row>69 && row<104)act(1);
    else if(row>=104 && row<138)waitSeconds=waitSeconds?0:3;
    else if(row>=138 && row<175)act(2);
    else if(row>=204)act(0);
    return 1;
}
void key(XPLMWindowID,char,XPLMKeyFlags,char,void*,int){}
XPLMCursorStatus cursor(XPLMWindowID,int,int,void*){return xplm_CursorDefault;}
int wheel(XPLMWindowID,int,int,int,int,void*){return 0;}
int rightClick(XPLMWindowID,int,int,XPLMMouseStatus,void*){return 0;}
}
PLUGIN_API int XPluginStart(char* name,char* signature,char* description){
    std::strcpy(name,"GeoShottr");
    std::strcpy(signature,"org.geoshottr.desktop");
    std::strcpy(description,"Geotag native screenshots with GeoShottr.");
#if APL
    XPLMEnableFeature("XPLM_USE_NATIVE_PATHS",1);
#endif
    XPLMGetSystemPath(root);
    lat=XPLMFindDataRef("sim/flightmodel/position/latitude");
    lon=XPLMFindDataRef("sim/flightmodel/position/longitude");
    alt=XPLMFindDataRef("sim/flightmodel/position/elevation");
    tail=XPLMFindDataRef("sim/aircraft/view/acf_tailnum");
    ground=XPLMFindDataRef("sim/flightmodel/failures/onground_any");
    screenshot=XPLMFindCommand("sim/operation/screenshot");
    int sim,sdk;XPLMHostApplicationID host;
    XPLMGetVersions(&sim,&sdk,&host);modern=sdk>=301;
    int width,height;XPLMGetScreenSize(&width,&height);
    XPLMCreateWindow_t params{};
    params.structSize=sizeof(params);
    params.left=width/2-165;params.right=params.left+330;
    params.top=height/2+120;params.bottom=params.top-240;
    params.drawWindowFunc=draw;params.handleMouseClickFunc=mouse;
    params.handleKeyFunc=key;params.handleCursorFunc=cursor;params.handleMouseWheelFunc=wheel;
    params.handleRightClickFunc=rightClick;
    params.decorateAsFloatingWindow=xplm_WindowDecorationRoundRectangle;
    params.layer=xplm_WindowLayerFloatingWindows;
    if(modern)window=XPLMCreateWindowEx(&params);
    else window=XPLMCreateWindow(params.left,params.top,params.right,params.bottom,0,draw,key,mouse,nullptr);
    if(!window)return 0;
    parentItem=XPLMAppendMenuItem(XPLMFindPluginsMenu(),"GeoShottr",nullptr,0);
    menu=XPLMCreateMenu("GeoShottr",XPLMFindPluginsMenu(),parentItem,clicked,nullptr);
    const char* ids[]={"geoshottr/toggle","geoshottr/capture","geoshottr/pause"};
    const char* labels[]={"Show or hide GeoShottr","Take geotagged screenshot","Pause or resume tagging"};
    for(int i=0;i<3;i++){
        commands[i]=XPLMCreateCommand(ids[i],labels[i]);
        XPLMAppendMenuItem(menu,labels[i],reinterpret_cast<void*>(intptr_t(i)),0);
    }
    return 1;
}
PLUGIN_API int XPluginEnable(){
#ifdef _WIN32
    WSADATA w{};
    if(WSAStartup(MAKEWORD(2,2),&w))return 0;
#endif
    client=socket(AF_INET,SOCK_DGRAM,0);
    if(client==INVALID_SOCKET)return 0;
    sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_port=htons(49736);addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    if(connect(client,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))<0){CLOSE(client);return 0;}
#ifdef _WIN32
    u_long on=1;ioctlsocket(client,FIONBIO,&on);
#else
    fcntl(client,F_SETFL,O_NONBLOCK);
#endif
    active=true;state=0;deadline=0;
    for(int i=0;i<3;i++)XPLMRegisterCommandHandler(commands[i],command,1,reinterpret_cast<void*>(intptr_t(i)));
    XPLMRegisterFlightLoopCallback(loop,.1f,nullptr);
    return 1;
}
PLUGIN_API void XPluginDisable(){
    if(!active)return;
    active=false;
    XPLMUnregisterFlightLoopCallback(loop,nullptr);
    for(int i=0;i<3;i++)XPLMUnregisterCommandHandler(commands[i],command,1,reinterpret_cast<void*>(intptr_t(i)));
    XPLMSetWindowIsVisible(window,0);
    CLOSE(client);client=INVALID_SOCKET;
#ifdef _WIN32
    WSACleanup();
#endif
}
PLUGIN_API void XPluginStop(){
    XPluginDisable();
    XPLMDestroyWindow(window);
    XPLMDestroyMenu(menu);XPLMRemoveMenuItem(XPLMFindPluginsMenu(),parentItem);
}
PLUGIN_API void XPluginReceiveMessage(XPLMPluginID,int,void*){}

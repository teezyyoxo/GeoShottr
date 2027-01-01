@echo off
setlocal
for /f "usebackq tokens=*" %%v in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%v"
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" || exit /b 1
if not exist build\native mkdir build\native
if not defined GS_SDK set "GS_SDK=.tools\msfs"
cl /nologo /O2 /MD /LD /std:c++20 /EHsc /permissive- /I"%GS_SDK%" native\windows\bridge.cpp native\windows\hdr.cpp native\windows\viewer.cpp /Fobuild\native\ /Febuild\native\bridge.dll /link "%GS_SDK%\SimConnect.lib" d3d11.lib dxgi.lib windowsapp.lib user32.lib ws2_32.lib shlwapi.lib advapi32.lib shell32.lib || exit /b 1

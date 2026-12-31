@echo off
setlocal
for /f "tokens=*" %%v in ('dir /b /s "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"') do set "VSWHERE=%%v"
for /f "tokens=*" %%v in ('call "%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath') do set "VS=%%v"
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" || exit /b 1
if not exist build\native mkdir build\native
cl /nologo /O2 /LD /MD /EHsc /std:c++17 /D_CRT_SECURE_NO_WARNINGS /DIBM=1 /DXPLM200 /DXPLM210 /DXPLM300 /DXPLM301 /I.tools\xplane\SDK\CHeaders\XPLM addons\xplane\GeoShottr.cpp /Fobuild\native\xp.obj /link /OUT:build\native\GeoShottr.xpl .tools\xplane\SDK\Libraries\Win\XPLM_64.lib ws2_32.lib || exit /b 1

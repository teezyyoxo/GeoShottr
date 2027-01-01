from pathlib import Path
import importlib.metadata
import sys
import os
import tomllib
import zipfile

root = Path(SPECPATH).parent
version = tomllib.loads((root/"pyproject.toml").read_text("utf8"))["project"]["version"]
data = [(str(root/name),".") for name in ("pyproject.toml","LICENSE","THIRD_PARTY.md")]
if os.getenv("GITHUB_REF") == "refs/tags/v" + version:
    marker=root/"build/release-version.txt"
    marker.write_text(version,encoding="ascii")
    data.append((str(marker),"."))
for name in ("app-256.png","hero.jpg","tray.svg","taskbar.svg","chevron.svg","chevron-up.svg","check.svg"):
    data.append((str(root/"images"/name),"images"))
data.append((str(root/"images/fonts"),"images/fonts"))
data.append((str(root/"data/places.zip"),"data"))
data.append((str(root/"data/airports.zip"),"data"))
# Package simulator-owned code as data so the freezer cannot strip, re-sign
# or resolve plugin symbols against the desktop application's libraries.
payload = root/"build/payload"
archive = root/"build/xp.zip"
with zipfile.ZipFile(archive, "w") as z:
    for p in (payload/"xp").rglob("*"):
        if p.is_file():
            z.write(p,p.relative_to(payload/"xp"))
data.append((str(archive),"build"))
if sys.platform=="win32":
    for kind in ("msfs2020","msfs2024"):
        data.append((str(payload/kind),"build/payload/"+kind))
for package in ("pillow","psutil","PySide6-Essentials","shiboken6","watchdog","platformdirs","piexif"):
    dist = importlib.metadata.distribution(package)
    for file in dist.files or ():
        if "license" in str(file).lower() and file.suffix.lower() in ("", ".txt",".md") and "dist-info" in str(file):
            data.append((str(file.locate()),"notices/"+package+"/"+str(Path(file).parent.name)))
for file in (root/"packaging/notices").glob("*.txt"):
    data.append((str(file),"notices"))
binaries = []
opts={}
if sys.platform=="win32":
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo,FixedFileInfo,StringFileInfo,StringTable,StringStruct,VarFileInfo,VarStruct)
    numbers=tuple(map(int,version.split("-")[0].split(".")))+(0,)
    strings={"CompanyName":"GeoShottr","FileVersion":version,"ProductName":"GeoShottr",
      "FileDescription":"GeoShottr","ProductVersion":version,"OriginalFilename":"GeoShottr.exe"}
    opts["version"]=VSVersionInfo(ffi=FixedFileInfo(filevers=numbers,prodvers=numbers,fileType=1),
        kids=[StringFileInfo([StringTable("040904B0",[StringStruct(k,v) for k,v in strings.items()])]),
              VarFileInfo([VarStruct("Translation",[1033,1200])])])
    opts["icon"]=str(root/"images/GeoShottr-2.ico")
    binaries.append((str(root/"build/native/bridge.dll"),"build/native"))
    data.append((str(root/"addons/msfs/controls.html"),"addons/msfs"))
# GeoShottr never evaluates Pillow ImageMath expressions. Keep both the wrapper
# and its native extension out of every desktop build (GHSA-rr9w-vmjp-9cg9).
a=Analysis([str(root/"python-simconnect-version/main.py")],pathex=[str(root/"src")],
   binaries=binaries,datas=data,hiddenimports=["PySide6.QtSvg"],
   excludes=["tkinter","numpy","pytest","PIL.ImageMath","PIL._imagingmath"])
if sys.platform=="darwin":
    opts["codesign_identity"]=os.getenv("MAC_SIGN_IDENTITY") or None
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name="GeoShottr",console=False,upx=False,**opts)
bundle=COLLECT(exe,a.binaries,a.datas,name="GeoShottr",upx=False)
if sys.platform=="darwin":
    app=BUNDLE(bundle,name="GeoShottr.app",icon=str(root/"images/GeoShottr.icns"),
        bundle_identifier="org.geoshottr.desktop",version=version.partition("-")[0],codesign_identity=opts["codesign_identity"])

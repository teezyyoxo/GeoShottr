"""Build, package and smoke-test on the target OS. Run at the repository root."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

import payload
import release

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
PY = sys.executable
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
TOOLS = ROOT / ".tools"
NATIVE = ROOT / "build/native"
DIST = ROOT / "dist/GeoShottr"
OUT = ROOT / "artifacts"
XP = NATIVE / "GeoShottr.xpl"
IDENTITY = os.getenv("MAC_SIGN_IDENTITY")
THUMBPRINT = os.getenv("WIN_CERT_SHA1")


def run(*args, **kwargs):
    subprocess.run([str(item) for item in args], check=True, **kwargs)


def download(url, name, digest):
    target = TOOLS / name
    if not target.exists():
        req = urllib.request.Request(
            url, headers={"Accept": "application/octet-stream", "User-Agent": "GeoShottr-build"}
        )
        with urllib.request.urlopen(req, timeout=90) as response, target.open("wb") as dest:
            shutil.copyfileobj(response, dest)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Review checksum of {name} before building")
    return target


def win_sign(file):
    if THUMBPRINT:
        run(
            "signtool",
            "sign",
            "/sha1",
            THUMBPRINT,
            "/fd",
            "SHA256",
            "/td",
            "SHA256",
            "/tr",
            "http://timestamp.digicert.com",
            file,
        )


def native():
    sdk = download(
        "https://developer.x-plane.com/wp-content/plugins/code-sample-generation/sdk_zip_files/XPSDK411.zip",
        "XPSDK411.zip",
        "1be812ee7ed32c9b317e49d1dc90c00e083910f1e7357f8304752c96f615f048",
    )
    with zipfile.ZipFile(sdk) as z:
        z.extractall(TOOLS / "xplane")
    NATIVE.mkdir(exist_ok=True, parents=True)
    if WINDOWS:
        run(PY, "scripts/msfs_sdk.py")
        for name in ("windows", "xplane"):
            run("cmd.exe", "/d", "/c", f"scripts\\build_{name}.cmd")
        win_sign(XP)
        win_sign(NATIVE / "bridge.dll")
    else:
        options = (
            ["-DAPL=1", "-arch", "x86_64", "-arch", "arm64", "-bundle", "-undefined", "dynamic_lookup"]
            if MAC
            else ["-DLIN=1", "-shared", "-fPIC"]
        )
        run(
            "c++",
            "-std=c++17",
            "-O2",
            "-DXPLM200",
            "-DXPLM210",
            "-DXPLM300",
            "-DXPLM301",
            "-I.tools/xplane/SDK/CHeaders/XPLM",
            *options,
            "addons/xplane/GeoShottr.cpp",
            "-o",
            XP,
        )
        if MAC:
            run(
                "codesign",
                "--force",
                "--sign",
                IDENTITY or "-",
                *(["--timestamp", "--options", "runtime"] if IDENTITY else []),
                XP,
            )
    payload.prepare()


def smoke(file):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GEOSHOTTR_HOME=tmp, QT_QPA_PLATFORM="offscreen")
        for flag in ("--self-test", "--ui-test"):
            run(file, flag, env=env, timeout=45, cwd=tmp)


def windows():
    base = OUT / f"GeoShottr-{VERSION}-windows-x64"
    exe = DIST / "GeoShottr.exe"
    win_sign(exe)
    iscc = next(
        (
            p
            for p in [
                TOOLS / "inno/ISCC.exe",
                Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe",
            ]
            if p.exists()
        ),
        "ISCC.exe",
    )
    sign = []
    if THUMBPRINT:
        sign = [
            "/DSignBuild",
            f"/Ssignapp=signtool sign /sha1 {THUMBPRINT} /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com $f",
        ]
    run(
        iscc,
        "/Q",
        f"/DAppVersion={VERSION}",
        f"/DNumericVersion={VERSION.partition('-')[0]}",
        *sign,
        "packaging/windows.iss",
    )
    archive = shutil.make_archive(str(base), "zip", DIST)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        unpacked = Path(tmp) / exe.name
        if unpacked.read_bytes() != exe.read_bytes():
            raise ValueError("Portable executable mismatch")
        smoke(unpacked)
    print("Windows portable EXE SHA-256", hashlib.sha256(exe.read_bytes()).hexdigest())


def linux():
    name = f"GeoShottr-{VERSION}-linux-x64"
    shutil.copy2("packaging/install.sh", DIST / "install.sh")
    (DIST / "install.sh").chmod(0o755)
    shutil.copy2("images/app-256.png", DIST / "geoshottr.png")
    shutil.make_archive(str(OUT / name), "gztar", DIST.parent, DIST.name)
    tool = download(
        "https://api.github.com/repos/AppImage/appimagetool/releases/assets/715388534",
        "appimagetool",
        "e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03",
    )
    tool.chmod(0o755)
    with tempfile.TemporaryDirectory() as tmp:
        appdir = Path(tmp) / "AppDir"
        appdir.mkdir()
        shutil.copytree(DIST, appdir / "usr/lib/geoshottr", symlinks=True)
        shutil.copy2("packaging/geoshottr.desktop", appdir)
        shutil.copy2(DIST / "geoshottr.png", appdir)
        launcher = appdir / "AppRun"
        launcher.write_text('#!/bin/sh\nexec "$APPDIR/usr/lib/geoshottr/GeoShottr" "$@"\n')
        launcher.chmod(0o755)
        image = OUT / (name + ".AppImage")
        run(tool, "--appimage-extract-and-run", appdir, image, env=dict(os.environ, ARCH="x86_64"))
        run(image, "--appimage-extract-and-run", "--self-test", timeout=60)


def mac():
    app = DIST.with_suffix(".app")
    image = OUT / f"GeoShottr-{VERSION}-macos-{platform.machine()}.dmg"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        run("ditto", app, stage / app.name)
        (stage / "Applications").symlink_to("/Applications")
        installer = stage / "Choose simulator add-ons.command"
        shutil.copy2("packaging/setup.command", installer)
        installer.chmod(0o755)
        run(
            "hdiutil",
            "create",
            "-volname",
            "GeoShottr",
            "-srcfolder",
            stage,
            "-ov",
            "-format",
            "UDZO",
            image,
        )
    if IDENTITY:
        run("codesign", "--timestamp", "--sign", IDENTITY, image)
        run(
            "xcrun",
            "notarytool",
            "submit",
            image,
            "--keychain-profile",
            os.environ["NOTARY_PROFILE"],
            "--wait",
        )
        run("xcrun", "stapler", "staple", image)
        run("xcrun", "stapler", "validate", image)
    run("hdiutil", "verify", image)


def build():
    os.chdir(ROOT)
    release.validate("v" + VERSION)
    TOOLS.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    if "--package-only" not in sys.argv:
        native()
    if "--native-only" in sys.argv:
        return
    run(PY, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "packaging/GeoShottr.spec")
    smoke(
        DIST.with_suffix(".app") / "Contents/MacOS/GeoShottr"
        if MAC
        else DIST / ("GeoShottr.exe" if WINDOWS else "GeoShottr")
    )
    if WINDOWS:
        windows()
    elif MAC:
        mac()
    else:
        linux()


if __name__ == "__main__":
    build()

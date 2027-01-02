# Building GeoShottr 2

Build on the target OS with Python 3.13. The active application is in `src/geoshottr`. The older Python launcher forwards to it. The C# projects are historical. See [the setup guide](GUIDE.md) for installation and [preview results](VALIDATION.md) for the current test coverage.

## Tools

- Windows x64 requires Visual Studio 2022 C++ tools, a current Windows SDK with C++/WinRT and Inno Setup 6. The build reads the SimConnect headers and library from the pinned Microsoft SDK installer. Review its EULA in `.tools/msfs`.
- Linux x64 requires a C++17 compiler, Qt desktop runtime libraries, OpenGL and the dependencies in [CI](../.github/workflows/ci.yml). The Linux build downloads a checksum-pinned appimagetool.
- macOS requires Xcode command-line tools. A native Python produces the matching desktop architecture. The X-Plane plugin targets Intel and Apple silicon.
- The build downloads and verifies the [X-Plane SDK](https://developer.x-plane.com/sdk/plugin-sdk-downloads/) under `.tools`. Keep SDK files out of the source tree you publish.

Create and activate a virtual environment at the repository root. Then run the following commands.

```sh
python -m pip install -e ".[test,build]"
python scripts/build.py --native-only
python -m pytest -q
python -m mypy src/geoshottr
python -m ruff check src scripts tests
python -m ruff format --check src scripts tests
python python-simconnect-version/main.py --self-test
python python-simconnect-version/main.py
```

For a complete build run `python scripts/build.py`. To reuse the native payload after the steps above run `python scripts/build.py --package-only`. The desktop bundle is in `dist` and installers and archives go in `artifacts`. Pass `--ui-test` to open the offline window briefly. Set `QT_QPA_PLATFORM=offscreen` for a headless test. To isolate preferences and logs for a test profile, set `GEOSHOTTR_HOME` to a disposable folder.

On Windows run `./scripts/test_installer.ps1` in PowerShell. It installs the package twice in a disposable folder to exercise clean setup and an in-place upgrade. It compares each installed executable to the portable build, runs the self-test and UI startup check, then verifies silent removal leaves a user-created file intact. It also checks setup and uninstall logs for suppressed errors. The test uses an isolated profile and skips the Start menu shortcut and Windows uninstall registration.

During an interactive uninstall, GeoShottr offers to remove registered simulator add-ons before the desktop files are removed. Silent uninstall leaves the add-ons in place and skips that dialog. Both paths remove a login entry only when it points to the executable being uninstalled.

The component tests create disposable simulator directories. Use `python scripts/release.py --local` to produce local Windows checksums.

## Capture and metadata reference

On Windows, [the native bridge](../native/windows/bridge.cpp) and [the Windows provider](../src/geoshottr/windows.py) share a SimConnect connection. The `msfs2024_capture` setting selects a method for Microsoft Flight Simulator 2024 only. The shortcut and toolbar use the same setting. Changing it reconnects the desktop provider without restarting the simulator. Installing or updating the toolbar requires a simulator restart.

| Setting | Source and timing | What to verify |
| --- | --- | --- |
| `window` (default) | Windows Graphics Capture at the window’s output resolution. Match GPS to the frame. | Check SDR and HDR, display changes and visible overlays. |
| `simconnect` | Send `CAPTURE_SCREENSHOT` on the connection thread. Use GPS at request time and wait up to 12 seconds for a new BMP in Pictures or Documents/Pictures. | Preserve the BMP. Convert a temporary copy to RGB PNG. A timeout must report failure without silently switching to Window. |
| `devmode` | Wait up to 90 seconds for a new PNG from the simulator’s Screenshot tool in the configured source folder. Use the position nearest file creation. | Check `original` or the exact dimensions for `2k` (1920 × 1080), `4k` (3840 × 2160) and `8k` (7680 × 4320). The pilot selects the size and UI visibility in MSFS. |

[Native file handling](../src/geoshottr/native_capture.py) snapshots the folder before the request and waits for one new, readable file with stable size and timestamps. Exercise the cancellation paths for a pause, session change, missing position and ambiguous files with `python -m pytest tests/test_native_capture.py`. The [live procedure](GUIDE.md#native-msfs-2024-capture) covers UI visibility and ReShade.

The Windows bridge checks the active monitor’s [DXGI color space](https://learn.microsoft.com/en-us/windows/win32/direct3darticles/high-dynamic-range) for each shot. [Windows Graphics Capture](https://learn.microsoft.com/en-us/windows/uwp/audio-video-camera/screen-capture) supplies FP16 scRGB on HDR displays. The encoder maps that frame to 16-bit BT.2100 PQ with [PNG cICP signaling](https://www.w3.org/TR/png-3/#cICP-chunk). This conversion quantizes color. The subsequent GPS pass preserves the encoded image data. The SDR JPEG and preview apply a highlight roll-off after decoding PQ.

Install ExifTool on PATH or set `EXIFTOOL` to the executable to enable independent GPS verification. Run `python scripts/check_captures.py "path/to/Captures"` on 1.x Game Bar captures with matching JPEGs under Geotagged. The script reads the originals, exports from temporary copies and checks the original hashes again. The 1.x fixture reader interprets the old altitude field as feet. It is a regression test for this dataset, not a migration command.

[Photo metadata](../src/geoshottr/photo_metadata.py) stores capture-time flight details in EXIF UserComment or falls back to XPKeywords when another comment exists. A custom layout travels with the photo. [Caption rendering](../src/geoshottr/captions.py) skips a line if any field on it is unavailable. Templates allow 12 lines, 512 characters and at most 2,000 UTF-8 bytes after estimated expansion. EXIF ImageDescription uses ASCII. JPEG XMP and IPTC carry the Unicode caption. Compare the same shot before and after a Gallery edit with **Keep EXIF** enabled, then export a private copy with it disabled.

```sh
exiftool -G1 -a -s -GPS:all -DateTimeOriginal -Make -Model -ImageDescription -Caption-Abstract -Description capture.jpg edit.jpg private.jpg
```

Check the GPS altitude reference as well as the value in meters. Compare the original, edit and private copy in a photo library separately. A metadata reader cannot confirm how that library displays imported fields.

## Simulator packages and data

The MSFS package uses a checked-in SDK-compiled SPB. If you edit [the registration](../addons/msfs/Panel/GeoShottr.xml), build [the project](../addons/msfs/Project.xml) with the official MSFS 2024 Package Tool, review its report and replace the SPB and its SHA-256 in `scripts/payload.py`. The script creates separate layouts and manifests for 2020 and 2024. Flight-test both. The plugin and panel are optional clients of the same desktop app.

Run `python scripts/places.py` only to update the bundled offline index. The Natural Earth 5.1.2 inputs have fixed hashes. The [GeoNames cities5000](https://download.geonames.org/export/dump/) feed changes regularly. The original input SHA-256 was `b33e6f8204ca6c68854624b66a419b0263f68b1322539a58be4170670a30149f`. Review changes to place tests and attribution before replacing the database. Rebuild icons with `python scripts/icons.py`. The banner layout takes a local cockpit image in [banner.html](banner.html).

## Releases

The version in `pyproject.toml` is `2.1.0-dev1` for tag `v2.1.0-dev1`. About, installer names, downloads and release notes keep the preview suffix. Simulator packages use the numeric target. A preview can update to the matching stable version. PyInstaller includes a release marker only for the matching Git tag. Untagged builds of a numeric release show `-dev` in About. Run with `--gallery` to open the library first. Finish or skip the tour after closing Gallery to start the simulator connections on first use.

For each new preview or release, put the version from `pyproject.toml` at the top of the changelog as a level-two heading. Run `python scripts/stamp_build.py "Describe the changes in this build"` once before packaging. This records a random six-character ID using lowercase letters and digits in both `src/geoshottr/build_info.py` and the changelog. Keep the two changes together. Repackaging the same build and running the platform jobs reuse the ID. The build and release scripts check it against the changelog. The release notes also include the marked capture callout from the README.

### Local Windows previews

Build once and run the isolated installer test above. Keep the installer and portable ZIP from the same build. The portable EXE depends on its adjacent `_internal` folder. Attach both packages and the checksum file to the GitHub prerelease. Keep generated binaries out of the source commit.

```sh
python scripts/release.py --local --tag v2.1.0-dev1
```

This writes `artifacts/SHA256SUMS.txt` and `build/notes.md`. The release notes also identify the EXE inside the ZIP. Create a draft with those notes and download its three assets into an empty `build/download` directory. Save the draft body as UTF-8 in `build/draft.md` and run the check below before publishing.

```sh
python scripts/release.py --local --tag v2.1.0-dev1 --verify build/download
```

### Hosted builds

[CI](../.github/workflows/ci.yml) tests the native components and packages. The [release workflow](../.github/workflows/release.yml) can be run manually to rehearse without publishing. Only a matching pushed version tag enters the publishing job. It creates a draft, verifies the downloaded assets and release text against the local digests and publishes after verification. A failed verification leaves the draft unpublished.

Signing is opt-in. On a configured build machine set `WIN_CERT_SHA1` for a Windows signing certificate with signtool on PATH, or `MAC_SIGN_IDENTITY` and `NOTARY_PROFILE` for Developer ID and a local notarytool profile. Hosted jobs without signing identities produce unsigned previews. No signing secrets are stored in this repository. Verify live simulator, platform and photo library behavior before labeling a build stable.

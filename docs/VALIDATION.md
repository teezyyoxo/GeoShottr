# GeoShottr preview checks

## 2.1.0-dev2 · Windows x64 · Build `q7ar6m`

All 177 automated tests passed with ExifTool available. Ruff and mypy passed. The installer passed isolated setup, upgrade, startup and removal checks. All 255 files in the [portable ZIP](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.1.0-dev2) matched the packaged application.

The dashboard keeps the shortcut label, keycaps and **Change…** button centered at window heights of 548, 720 and 900 pixels. Tests covered recording, canceling, clearing, reserved keys, saving and reopening. The saved combination reached the SimConnect configuration. X-Plane display preferences remained separate for each edition.

**Still to verify in flight** — Change the MSFS shortcut while connected, wait for **Ready** and check that only the new combination captures. Confirm it stays inactive when the simulator loses focus.

## 2.1.0-dev1 · Windows x64 · Build `mumxq3`

The Windows build passed 175 automated tests with ExifTool available. Ruff lint and formatting checks and mypy passed. The tests use synthetic simulator responses and saved images. Live flights remain a separate check.

| Area | Result |
| --- | --- |
| Installation | Clean install, in-place upgrade, app startup and silent uninstall passed in an isolated profile. A user-created file survived removal. An upgrade from `4jzzwr` kept the existing settings file byte for byte. |
| Downloads | All 255 files in the portable ZIP and installed app payload matched the Windows build. The installer and application are unsigned. Compare downloads with the [release checksums](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.1.0-dev1). |
| Dashboard | Confirmed the running app shows Gallery, the menu and the sidebar toggle in that order. The sidebar ends with Open folder and Flights. |
| Photo metadata | Tests cover coordinates, altitude, optional camera fields, custom captions, edited copies and metadata removal. Earlier iPhone imports showed the same map pin on a JPEG and its edit. The private copy had no pin. The newest captions and camera fields still need a fresh device import. |
| Capture | Window is the GeoShottr default. Tests cover simulated BMP capture, generated 8K inputs, incorrect sizes, cancellation and missing or ambiguous files. Real MSFS 2024 output, UI visibility, ReShade and HDR still need [live comparisons](GUIDE.md#native-msfs-2024-capture). |

## Earlier preview results

| Check | Observed result |
| --- | --- |
| MSFS 2024 native capture · build `ce97r3` | A simulated SimConnect response exercised the BMP handoff. A generated 7680 × 4320 DevMode input retained the original PNG image stream and received the position near file creation. Tests rejected a wrong size, multiple files, a timeout, missing GPS, pause and a flight change. The native event, UI visibility and ReShade still need live checks. |
| Windows x64 · build `rq82v3` | 67 tests passed with ExifTool, including returning from Gallery to a hidden main window by button, Esc and window close. The app loaded the SimConnect bridge and passed its synthetic HDR self-test. |
| Gallery and recovery | Loaded 41 existing JPEGs. Verified GPS in edited PNG, JPEG and WebP copies. Opened a cropped version in a separate process, checked independent history and redo, and verified the restored original against the initial SHA-256. Tests also cover reconnecting a moved source, a changed original, GPS removal, and reimporting a LUT with the same size and timestamp. |
| Live map | Checked coastlines and towns with synthetic positions in the US and Europe. Tests cover the date line, speed and altitude zoom, session changes and disconnection. Live simulator testing remains open. |
| Updates | Local fixtures cover an empty GitHub release feed, stable version ordering, checksum mismatches, incomplete downloads, auto-update scheduling and the Windows installer command. A live upgrade from a published stable release remains untested. |
| HDR and 8K · build `qsbwe2` | Converted a synthetic 7680 × 4320 FP16 frame. ExifTool confirmed a 16-bit full-range BT.2100 PQ PNG and GPS in both exports. The tone-mapped JPEG and HDR PNG kept the full dimensions. No live MSFS frame or HDR monitor was used. |
| Real PNGs | All 41 matching PNG and old JPEG pairs retained their original SHA-256. Each new PNG decoded identically. Removing its new EXIF chunk reproduced every byte of the source. Median writer time was 31.3 ms and p95 was 41.8 ms on this machine, excluding capture, file settling and queue delay. |
| Independent readback | ExifTool read the new 2560 × 1440 harbor PNG as New York City, NY at 40.6609964° N, 74.0270239° W and 912.96 m. The test used the previous JPEG’s coordinates and converted its old feet value to meters. |
| Folder and position timing | A loopback X-Plane peer supplied positions during 20 delayed file writes at two per second. The watcher produced 20 outputs. Tests also cover missing and stale samples, duplicate messages, pause, partial pairs, port changes and ambiguous captures. |
| Windows packages | Extracted ZIP and disposable installer passed offline self-test and UI startup. Installed, archived and staged EXEs matched. Silent uninstall removed the test app. Add-on tests used temporary simulator layouts. |
| Linux x64 · build `6t7c2t` | 58 tests passed in a Debian container. Six tests for Windows or compiled simulator payloads were skipped. X11, Wayland and AppImage launch checks were performed on an earlier preview. |
| Workflows | Both YAML files passed actionlint. The Windows preview uses locally built packages. |
| MSFS toolbar | The 2024 SDK produced a registration file without reported compilation errors. Its wrapper stalled on exit. Packaging uses the reviewed registration hash and generates the layouts separately. Both simulator versions need in-flight validation. |
| macOS | Packaging and plugin build steps are implemented. No macOS runtime, Apple signing identity or notarization was available for this preview. |

## Before a stable release

Test MSFS 2020 and 2024 separately, and X-Plane 11 and 12 separately on each supported OS. Check the system tray, monitor scaling, simulator-only bindings, focus changes, panel hide and reopen, nearby airport positions and reconnects. Confirm photo-library behavior on PNG and JPEG. Exercise interactive setup and removal with the simulator closed and a relocated installation. The [flight test guide](GUIDE.md) lists useful details for a report.

Use the MSFS shortcut and toolbar on both SDR and HDR displays. Check the same scene in an HDR-aware viewer and compare sunlit clouds, cockpit shadows and instrument colors with the SDR JPEG. Verify the window dimensions, GPS and file counts in all three export modes. Check switching between monitors, changing Windows HDR between captures and live 8K where available.

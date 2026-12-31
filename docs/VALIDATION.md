# GeoShottr 2.0.0 preview checks

These results describe the local preview. A simulator connection, toolbar registration and photographic quality in live flight still need separate checks.

| Check | Observed result |
| --- | --- |
| Windows x64 · build `rq82v3` | 67 tests passed with ExifTool, including returning from Gallery to a hidden main window by button, Esc and window close. The app loaded the SimConnect bridge and passed its synthetic HDR self-test. |
| Standalone flight checklist | In an isolated Edge profile, upgraded sample saves from both the 36-check and 54-check versions. Confirmed the original flags, notes, checkmarks and expanded sections survived. Verified the 103-check version after reload, including report export, JSON backup and legacy restore. |
| Gallery and recovery | Loaded 41 existing JPEGs. Verified GPS in edited PNG, JPEG and WebP copies. Opened a cropped version in a separate process, checked independent history and redo, and verified the restored original against the initial SHA-256. Tests also cover reconnecting a moved source, a changed original, GPS removal, and reimporting a LUT with the same size and timestamp. |
| Live map | Checked coastlines and towns with synthetic positions in the US and Europe. Tests cover the date line, speed and altitude zoom, session changes and disconnection. Live simulator testing remains open. |
| Updates | Checked the empty GitHub release feed. Local fixtures cover stable version ordering, checksum mismatches, incomplete downloads, auto-update scheduling and the Windows installer command. A live upgrade from a published release remains untested. |
| HDR and 8K · build `qsbwe2` | Converted a synthetic 7680 × 4320 FP16 frame. ExifTool confirmed a 16-bit full-range BT.2100 PQ PNG and GPS in both exports. The tone-mapped JPEG and HDR PNG kept the full dimensions. No live MSFS frame or HDR monitor was used. |
| Real PNGs | All 41 matching PNG and old JPEG pairs retained their original SHA-256. Each new PNG decoded identically. Removing its new EXIF chunk reproduced every byte of the source. Median writer time was 31.3 ms and p95 was 41.8 ms on this machine, excluding capture, file settling and queue delay. |
| Independent readback | ExifTool read the new 2560 × 1440 harbor PNG as New York City, NY at 40.6609964° N, 74.0270239° W and 912.96 m. The test used the previous JPEG’s coordinates and converted its old feet value to meters. |
| Folder and position timing | A loopback X-Plane peer supplied positions during 20 delayed file writes at two per second. The watcher produced 20 outputs. Tests also cover missing and stale samples, duplicate messages, pause, partial pairs, port changes and ambiguous captures. |
| Windows packages | Extracted ZIP and disposable installer passed offline self-test and UI startup. Installed, archived and staged EXEs matched. Silent uninstall removed the test app. Add-on tests used temporary simulator layouts. |
| Linux x64 · build `6t7c2t` | 58 tests passed in a Debian container. Six tests for Windows or compiled simulator payloads were skipped. X11, Wayland and AppImage launch checks were performed on an earlier preview. |
| Workflows | Both YAML files passed actionlint. Local release generation and digest comparison passed. No hosted run or release was performed. |
| MSFS toolbar | The 2024 SDK produced a registration file without reported compilation errors. Its wrapper stalled on exit. Packaging uses the reviewed registration hash and generates the layouts separately. Both simulator versions need in-flight validation. |
| macOS | Packaging and plugin build steps are implemented. No macOS runtime, Apple signing identity or notarization was available for this preview. |

## Before a stable release

Test MSFS 2020 and 2024 separately, and X-Plane 11 and 12 separately on each supported OS. Check the system tray, monitor scaling, simulator-only bindings, focus changes, panel hide and reopen, nearby airport positions and reconnects. Confirm photo-library behavior on PNG and JPEG. Exercise interactive setup and removal with the simulator closed and a relocated installation. The [flight test guide](GUIDE.md) lists useful details for a report.

Use the MSFS shortcut and toolbar on both SDR and HDR displays. Check the same scene in an HDR-aware viewer and compare sunlit clouds, cockpit shadows and instrument colors with the SDR JPEG. Verify the window dimensions, GPS and file counts in all three export modes. Check switching between monitors, changing Windows HDR between captures and live 8K where available.

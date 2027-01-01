# GeoShottr 2.0 implementation plan

## Roadmap

### 2.0.0-dev2 · Gallery photo viewer

- [x] Double-click a photo in Gallery to open a read-only, full-resolution viewer. Present GeoShottr HDR PNGs on compatible Windows HDR displays with an SDR fallback.
- [x] Browse the current folder and search results with **Left** and **Right**.
- [x] Offer **Fit** and **100%** zoom with panning. At 100%, one image pixel occupies one physical display pixel.
- [x] Put an **Edit** button in the viewer and keep **Edit photo** in Gallery for direct access.
- [x] Verify 4K pixel detail, selection on return and unchanged file and edit history after viewing.
- [ ] Compare a live HDR capture on an HDR display and an SDR display, including moving the viewer between them.

## Original 2.0 plan

**Goal** — Take a screenshot during a flight and find a full-resolution, geotagged copy in `Geotagged`. The original stays untouched. A pilot who uses Game Bar, NVIDIA or X-Plane's own screenshot key can keep doing so.

**First deliverable** — Ship the PNG exporter and correct the altitude units behind the current Windows workflow. Then connect the desktop window, shortcuts, X-Plane and optional in-flight controls to that same exporter. Setup detects each simulator and lets pilots select any combination of add-ons or install just the desktop app. Every milestone below is proposed, including the 2.0 version number.

**Why start here?** All 41 supplied PNGs accepted a GPS block in memory with zero pixel changes. The current exporter also has an altitude bug that affects the meaning of every new altitude tag. Fixing both gives existing pilots an immediate benefit while the new interface and simulator integrations are tested.

[Build order](#build-order) · [Review](#what-the-review-found) · [Export](#1-lossless-exports) · [Performance](#2-capture-timing-and-performance) · [Desktop](#3-desktop-and-tray) · [Simulators](#4-simulators-and-shortcuts) · [In-flight controls](#in-flight-controls) · [Logging](#5-diagnostics) · [Setup](#simulator-detection-and-component-selection) · [Releases](#github-actions) · [README](#7-readme-and-art-direction) · [Validation](#release-checklist)

## Build order

| Milestone | Work to merge | Exit test |
| --- | --- | --- |
| A · Baseline and image core | Add a package scaffold, synthetic fixtures and CI. Extract the writer, fix GPS, and route the current watcher through it. Investigate SDK packaging and native input now. | One source PNG produces one safe lossless copy with independently readable GPS. Keep a JPEG compatibility setting. |
| B · Capture engine | Separate session, telemetry, watcher and workers. Add settings, state events and diagnostics. | A simulated burst, slow writers and disconnects pass without bad tags or UI stalls. |
| C · Windows preview | Add the window, tray, new icon, SimConnect bindings, window capture and MSFS toolbar package. Build a portable ZIP and per-user installer with simulator selection in CI. | Validate a flight, a focus change, a reconnect, a panel-free screenshot and an upgrade on Windows. |
| D · X-Plane preview | Start the UDP simulator and fixture tests alongside B. Integrate native screenshots, the optional Plugins menu and Linux and macOS setup with the shared UI. | Each package passes offline smoke tests. Publish a clearly labelled beta for live compatibility reports. |
| E · Release | Run the compatibility checklist, test the release pipeline, finalize artwork and short README, and document any outstanding platform limits. | A clean install exports a verifiable example. Downloaded assets match the checksums printed on the release. |

**Suggested structure.** Keep Python and move the working code into `src/geoshottr/` with `domain/` for positions and jobs, `providers/` for SimConnect and X-Plane, `capture/` for folders and shortcuts, `export/` for image handling and `ui/` for PySide6. Keep settings and logging shared. Put the Windows helper in `native/windows/`, packaging in `packaging/` and fixtures in `tests/`. Retain a thin launcher at the old Python path for one transition release.

## What the review found

Baseline **`c055d0b`** on `master`, GeoShottr 1.8.0. A fetch including tags showed zero commits ahead or behind `origin/master`. No tags were fetched. The review covered the 23 tracked files, including both C# projects, the examples, artwork and the packaged executable's file list and version resources. The EXE was inspected without launching it.

### Evidence from the supplied captures

All 41 JPEGs in the shared `Geotagged` folder had a matching 2560 × 1440 RGBA source PNG. The table describes those pairs only. No photos or machine-specific paths are included in this repository change.

| Check | Result | What it means |
| --- | --- | --- |
| Decode each pair and count pixels where at least one RGB channel differs | 41 of 41 pairs differed. Median 81.84% of pixels, range 41.04–85.86% | Quality 100 is still lossy. The median mean absolute channel difference was only 0.47 on a 0–255 scale. Pixel difference is not a measure of perceived quality. |
| Insert GPS in memory, read back with Pillow, compare decoded RGBA and remove only the inserted chunk | 41 of 41 matched pixel for pixel and reconstructed the exact source bytes. All source hashes verified unchanged. | A metadata-only path is practical for these captures. The test used piexif 1.1.3 and local Pillow 13.0.0. It did not exercise a photo library or live simulator. |
| Compare storage | 253.9 MB of originals, 136.7 MB of JPEGs. The test GPS block added 180 bytes per PNG. | Budget another 254 MB for lossless copies of this set. Only the metadata overhead is tiny. A different tag set will change that overhead. |
| Inspect metadata | All sources had sRGB, gamma and Game DVR text including author and identifier fields. All JPEGs had latitude, longitude and altitude but lacked the altitude reference. | Retain color metadata. Provide a share option that removes Game DVR personal fields. Never publish raw inputs as test fixtures. |
| Exercise the current exporter with synthetic positions | 10,000 ft read back as 10,000 m. At −100 ft the unsigned field failed to serialize. The separate PNG trial passed on synthetic 8- and 16-bit RGBA. | Correct units for new exports. Historical altitude and position timing cannot be confirmed from the files alone. |

The trial reused each JPEG's horizontal coordinates and treated its altitude as feet for the conversion test only. It checked chunk CRCs, GPS readback and byte identity. The synthetic data and private sample checks should become repeatable tests in milestone A. **Never repair the existing library automatically.** A future opt-in repair tool would need a preview, evidence of the source units and a new destination.

### Repository findings, in priority order

| Area | Evidence in 1.8.0 | Action |
| --- | --- | --- |
| Export correctness | [main.py, lines 95–189](../python-simconnect-version/main.py#L95-L189) converts to RGB JPEG, rebuilds EXIF, drops alpha, omits `GPSAltitudeRef` from the write, and sets a fictional phone model. Files with the same stem can collide. | Start with section 1. Replace the hard-coded model with an optional custom field. |
| Distribution | The legacy 1.8.0 executable was last updated in [commit `c190310`](https://github.com/teezyyoxo/GeoShottr/commit/c190310645c25e9f5f424c7257afd79dcb6d090e), before the single-pass JPEG change in `bab7ca2`. It is unsigned, lacks Windows product version data and contains the Python SimConnect package but no separately listed `SimConnect.dll`. The installed wrapper loads that DLL by path. | Treat a packaged launch and real connection on a clean Windows machine as release tests. The bundle inspection alone cannot establish whether the DLL loads successfully. |
| Timing and failures | [The monitoring loop](../python-simconnect-version/main.py#L191-L325) rescans every second, filters on a literal MSFS name, reads telemetry sequentially, sleeps three seconds per shot and can mark failed jobs seen. The size heuristic only changes the message. | Capture a timestamp and session immediately, wait for file completion asynchronously and retain failure reasons. |
| UI and logs | [Tray and shutdown](../python-simconnect-version/main.py#L327-L382) offer only Quit and a daemon worker. Console-only failures disappear in a windowed build. [Diagnostics](../python-simconnect-version/diagnostic.py) duplicate paths and check importability. | Share the same runtime checks, state and shutdown sequence between the window, tray and diagnostics. |
| Build inputs | [80 pinned packages](../python-simconnect-version/requirements.txt) include unrelated web and bot packages. [GeoShottr.spec](../python-simconnect-version/GeoShottr.spec) and [main.spec](../python-simconnect-version/main.spec) disagree on paths, name and version. The latter has absolute development paths. [version.py](../python-simconnect-version/version.py) is a third version source. | One package definition, one version, one portable build entry point. Add tests and CI, both absent today. |
| C# history | [SimConnect](../simconnect-version/source/repos/GeoShot/GeoShot/Program.cs) dispatches in a tight loop. [FSUIPC](../fsuipc-version/source/repos/GeoShot/GeoShot/Program.cs) polls LVars. Both solutions use local SDK references and stop at position reporting. | Keep as historical references outside the shipping build. Do not maintain three applications. |
| Project and assets | [README](../README.md) claims `.env` handling absent from the code, incorrect PNG limitations and a missing MIT license file. [Changelog](../CHANGELOG.md) records earlier conversion, timing and packaging regressions. The sample JPEG and ExifTool screenshot show different coordinates. All five ICO sizes have opaque backgrounds. | Refresh examples as one matched set, retain version history, retire the placeholder `examples/nada`, add Python/build exclusions to [the ignore file](../.gitignore) and keep [line-ending defaults](../.gitattributes). |

## 1. Lossless exports

1. **Default to Original PNG + GPS.** Create a sibling `Geotagged/<stem>.png`. Offer PNG + JPEG and JPEG only as explicit choices. Label JPEG as lossy. Keep the current single-pass 4:4:4 option for compatibility. If a JPEG is supplied as input, change only its metadata and test that the compressed scan data is identical. Never imply that conversion can recover earlier losses.
2. **Copy the compressed image stream.** Check the signature, bounded chunk lengths, order, CRCs and end marker. Stream every unchanged chunk, including `IDAT`, palette, transparency, ICC, gamma and color information. Write one [PNG eXIf chunk](https://www.w3.org/TR/png-3/#eXIf) before the first `IDAT`, with a TIFF payload and fresh CRC. Strip the JPEG-specific EXIF prefix from the serializer output. No raster conversion, resizing or re-encoding belongs in this path.
3. **Handle existing metadata deliberately.** Preserve unrelated tags and orientation when merging. Never append duplicate EXIF or silently overwrite conflicting GPS. Default to skipping conflicting positions with an explicit replace-on-copy option. For malformed, unsupported or unsafe-to-round-trip metadata, leave the source alone and flag the job. Offer a separate sharing preset that strips Game DVR author and identifier metadata while retaining GPS and color. Explain that GPS remains visible.
4. **Normalize once at the provider.** Request degrees explicitly for MSFS coordinates. Convert feet to meters with × 0.3048. Use X-Plane MSL elevation in meters, never height above ground. Validate finite values and coordinate bounds, allowing zero. Encode unsigned DMS rationals with carry at 60 seconds, hemisphere references, GPS version and absolute altitude with [reference 0 above or 1 below sea level](https://developer.android.com/reference/androidx/exifinterface/media/ExifInterface#TAG_GPS_ALTITUDE_REF). Add UTC capture time only when known. Display feet or meters independently. Use GeoShottr as software and the sim name as optional attribution.
5. **Publish only validated results.** Stage in the destination directory, verify the metadata, then commit atomically with no overwrite. Suffix collisions deterministically and exclude temporary/output paths from watching. A failed companion JPEG must leave the good PNG intact. Retries use the original telemetry snapshot.

**Proof required.** Test 8/16-bit, palette, alpha, ICC, split image chunks, large images, existing EXIF, malformed files, read-only output, disk full and duplicate names. Compare decoded samples with a depth-aware decoder and hash all original image chunks. Use ExifTool as an independent CI reader. Test all quadrants, zero, ±90/180°, −100 ft → −30.48 m and 10,000 ft → 3,048 m. Require round-trip error ≤0.000001° and ≤0.01 m relative to the supplied sample.

## 2. Capture timing and performance

**A job carries the shot's position.** A telemetry worker records a short ring buffer of timestamped fixes for each simulator session. Start at 5 Hz for 30 seconds. Each fix contains provider, session ID, monotonic receipt time, UTC, latitude, longitude and MSL meters. Clear on reconnect, flight change, sleep or teleport. Never mix fields from different sessions or use a later flight to fill a gap.

- For direct capture, match the frame timestamp to the nearest valid fix. For folder input, record the first file event immediately. Prefer a trustworthy creation timestamp mapped into that session when available. Mark file timing as approximate. A delayed copy from another flight must be skipped. Treat a nearest fix over one second away as stale initially and measure real offsets before tuning.
- Replace constant directory scans with native filesystem events such as `watchdog` creation and move events. Baseline existing files on startup, coalesce duplicate notifications, detect replaced files and retry missing directories with backoff. Reconcile after event loss, resume or a disconnected volume. Keep bounded polling for filesystems without reliable notifications.
- Wait for stable size and modification time plus a complete, readable file. Retry locks and partial writes for up to 15 seconds without blocking other captures. Use a bounded queue of paths and fixes, initially 64 jobs and two workers. Keep direct frame buffers separately bounded. Report backpressure, preserve originals and allow retry with the saved fix. Never silently discard jobs.
- Decode thumbnails on demand outside the UI thread. Track a small recent history, clearable by the user. On quit, stop accepting shortcuts and files, finish or safely cancel queued writes, disconnect providers, join workers and flush logs. Test a second launch and restore the existing window.

**Proposed performance targets.** Benchmark on the same SSD and machine before and after the change. Record p50/p95 time from file readiness to verified output, peak memory, idle CPU and queue depth. Aim for under 1% idle CPU, p95 under one second for 1440p PNG copies, and zero missing or duplicate exports in 20 shots at two per second. Include 4K, 5120 × 2880 and 8K stress cases. The metadata writer's memory should stay bounded as resolution grows. These are targets to measure.

## 3. Desktop and tray

Use [PySide6](https://doc.qt.io/qtforpython-6/) for a single desktop event loop. Prefer Qt Widgets with native dialogs, system fonts, keyboard focus and light, dark and system modes. The trade-off is a larger download. Measure packaged startup and memory before expanding dependencies.

| Surface | Pilot controls and feedback |
| --- | --- |
| First run | Detect familiar Game Bar and NVIDIA locations. Pick X-Plane's installation or Output folder. Confirm which simulator owns each folder, test write access and preview an output path. Never process the backlog automatically. |
| Main window | Show simulator, Waiting / Ready / Paused / Needs attention, last successful image, actual format, resolution, coordinates, altitude and timestamp. Put Pause, Open folder and Retry next to what they affect. Explain missing telemetry in plain language. |
| Capture | Choose simulator or Auto, monitored folders, optional filename filters, shortcut and capture method. If both sims are live, prefer the folder's explicit owner or ask for a choice. Disable ambiguous captures. |
| Output | Select PNG, PNG + JPEG or JPEG, destination, filename template with live preview, feet/meters, optional model name, privacy preset and conflict handling. Preserve the default sibling directory. |
| General | Start at login, launch minimized, close to tray, sound/notification preferences, appearance, recent-history retention and diagnostics. Make startup opt-in. No automatic simulator config edits. |

Save versioned settings atomically in user-specific OS locations with `platformdirs`. Import only explicitly selected legacy `SCREENSHOT_PATH_n` entries if present and show the proposed changes first. Migrate known defaults. Keep the previous settings on parse failure. Never depend on the working directory.

**Icon brief.** Draw a small aircraft or navigation arrow in four viewfinder corners, with enough negative space to survive 16 px. One warm accent on deep blue for the app, monochrome silhouette for the tray. Redraw small sizes on a pixel grid. Export an editable SVG master, transparent [Windows ICO sizes](https://learn.microsoft.com/en-us/windows/apps/design/iconography/app-icon-construction) from 16 through 256, macOS ICNS and [menu bar template](https://developer.apple.com/design/human-interface-guidelines/the-menu-bar), and Linux hicolor assets. Apply to the app window, taskbar, installer and shortcuts.

The tray menu shows state, Open GeoShottr, Pause/Resume, Open last folder, Diagnostics and Quit. Change shape and text for paused or disconnected states. When [the desktop has no usable tray](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSystemTrayIcon.html), keep a reachable window and disable hide-to-tray.

## 4. Simulators and shortcuts

Interpret “combinations” as configurable keyboard chords. A GeoShottr shortcut only acts during a live flight with fresh data, monitoring enabled and the target simulator in front. No system-wide keyboard hook. Suppress repeats until key-up. When backgrounded, disconnected, suspended, rebinding or exiting, immediately disarm and reject late callbacks. A user-paused GeoShottr stops exports. A paused simulator may still have a valid stationary fix.

### MSFS 2020 and 2024 on Windows

- Keep watched capture folders as the lowest-risk path for Game Bar, NVIDIA and high-resolution shots. Isolate Windows dependencies from all other imports. Probe the [official SimConnect SDK](https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/SimConnect_SDK.htm) in milestone A. Prefer a small x64 Windows bridge for grouped position samples, lifecycle events, input and capture. Test a 2020-compatible SDK build against [both simulator versions](https://docs.flightsimulator.com/msfs2024/retail/programming-apis/simconnect/simconnect-sdk/). Package the required runtime explicitly after checking redistribution terms.
- The installed 0.4.26 wrapper exposes the earlier input mapping and has a busy wait during connection. Avoid blocking Qt on it. Give the bridge one owner thread, timeouts and cancellable reconnects. Pin the SDK used by release CI on a provisioned Windows runner if it cannot be acquired automatically. Use a fake bridge for pull requests.
- Record a chord in settings, translate supported keys to [SimConnect EX1 input events](https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/API_Reference/InputEvents/SimConnect_MapInputEventToClientEvent_EX1.htm), reject reserved or duplicate bindings and offer a test. Leave other sim controls unmasked. Verify the foreground window belongs to the selected simulator before requesting a frame.
- Use [Windows Graphics Capture targeting that window](https://learn.microsoft.com/en-us/windows/win32/api/windows.graphics.capture.interop/nf-windows-graphics-capture-interop-igraphicscaptureiteminterop-createforwindow). Encode a native-size SDR frame as PNG once. Test borderless, fullscreen, scaling, multiple monitors and focus changes. Losslessness starts at the captured frame. For HDR, test the [capture pixel format and color pipeline](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture) separately. If unsupported, explain and offer watched PNGs. Never silently grab the desktop, tone-map or downscale.

### X-Plane 11 and 12 on Windows, macOS and Linux

1. Use the built-in **Take Screenshot** command. The [11 manual](https://www.x-plane.com/manuals/desktop/11/) and [12 manual](https://www.x-plane.com/manuals/desktop/) describe Shift + Space and PNGs in `Output`. Guide the pilot through changing the key in X-Plane's keyboard settings. The sim owns this binding. GeoShottr controls tagging, so pausing it still allows native screenshots. This avoids global key and screen-recording permissions, including on Wayland.
2. Start with read-only local UDP `RREF` subscriptions for [the aircraft position datarefs](https://developer.x-plane.com/article/movingtheplane/) under `sim/flightmodel/position/` — `latitude`, `longitude`, `elevation`. Start on loopback port 49000, allow a custom port, use an ephemeral receive port, match sender and IDs, combine only fresh fields, unsubscribe on shutdown and reconnect after timeouts. Use the [UDP sample](https://github.com/charlylima/XPlaneUDP/blob/master/examples/XPlane10UdpRequestDataRefs.py) as a starting point. Check packet format and float precision against genuine captures.
3. Do not require the [local web API](https://developer.x-plane.com/article/x-plane-web-api/). It starts at 12.1.1 and adds command support at 12.1.4. Use it later only if it measurably improves precision or reliability. Treat future 12.x versions as compatibility targets and retest them.
4. Build a local fake UDP peer and folder writer. Replay known routes, out-of-order and missing fields, stale fixes, loss, duplicate events, pause, restart and a changed port. Test PNGs without MSFS in the filename. Confirm that idle, unrelated or imported images in a shared folder are ignored. Calibrate the X-Plane filter with genuine output names.

**Validation without an installation.** Include a simulator-free self-test in each package that feeds the real parser and exporter using temporary files. Prepare a short tester form for simulator build, OS/architecture, screenshot route, airport, expected position, displayed MSL units, export result and optional redacted log. Ask volunteer testers to capture on the ground and in flight, then reconnect and take another shot. Track every version/OS pair separately. Keep untested pairs labelled experimental. Offline CI alone cannot establish compatibility.

### In-flight controls

**The panel's job is to take a clean shot and confirm the location was saved without leaving the cockpit.** Both add-ons are optional clients of the desktop engine. Keep folder selection, advanced metadata, history, image encoding and logging in the desktop app.

| What the pilot sees | What happens |
| --- | --- |
| Ready, waiting for position, paused, or desktop app offline | Show current aircraft coordinates, altitude with units, chosen export format and last save result. Disable capture with a useful reason when unavailable. |
| **Take screenshot** with an optional 3-second delay | Hide the panel and let the toolbar retract. Wait for a fresh rendered frame, then match the position at that moment. Confirm the save after the frame is captured. If toolbar hiding proves unreliable, use a close-then-capture countdown and test on each sim. Never hide unrelated overlays. |
| **Pause tagging / Resume** | Change the same state as the desktop tray. Leave the simulator's own screenshot function alone. |
| **Last shot** | Show saved, still writing, or a specific failure. Acknowledge success only after the final file and GPS are verified. Leave the panel closed until reopened. |

**MSFS 2020 and 2024.** In `addons/msfs/`, build a Community package with an original toolbar SVG, panel definition and bundled HTML/CSS/JS. Validate registration, visibility and close/reopen behavior in both versions before promising parity. [Existing toolbar implementations](https://hangaraddons.com/help/how-to-make-an-msfs-toolbar-panel-40870c24) establish feasibility. As the first technical test, exchange a heartbeat, version, shot sequence, acknowledgement and state codes via namespaced [numeric L variables](https://docs.flightsimulator.com/msfs2024/retail/programming-apis/javascript/simvar.js/) and [SimConnect](https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/API_Reference/Events_And_Data/SimConnect_AddToDataDefinition.htm). Prove the panel's JS context can read and write them in each sim. If unavailable, evaluate a bundled panel with a loopback-only desktop channel. Keep the timer and capture in the desktop app so closing the panel cannot cancel a pending request.

**X-Plane 11 and 12.** Use the native top bar **Plugins → GeoShottr** entry, a small [floating window](https://developer.x-plane.com/sdk/XPLMCreateWindowEx/) and [bindable commands](https://developer.x-plane.com/sdk/XPLMUtilities/) for show/hide, capture and pause. This follows the [X-Plane menu API](https://developer.x-plane.com/sdk/XPLMMenus/). Build a thin C/C++ plugin in `addons/xplane/` for Windows, macOS and Linux. Target [XPLM 3.0 for modern windows on 11.10+](https://developer.x-plane.com/sdk/plugin-sdk-downloads/), with a legacy menu/command path for earlier 11.x and no mandatory 12-only APIs. Include compatible Intel and Apple silicon slices where applicable.

On the simulator thread, resolve and trigger the native screenshot command after the window is hidden. Verify `sim/operation/screenshot` against that installation's `Commands.txt`. Report a capture ID, timestamp and double-precision position to the desktop over local IPC. Match exactly one new PNG in that installation's Output folder within a bounded window, skip ambiguous matches and expire missing files. Prefer the plugin snapshot over the UDP fallback for that shot. Keep file I/O and waiting off the simulator thread. Unregister callbacks on disable. With no plugin, native capture plus UDP monitoring remains available.

**Shared contract.** Allow only status, capture, pause and resume. Use per-session request IDs, expiry, duplicate suppression, version checks and explicit acknowledgements. Never accept arbitrary paths or commands. Reopening a panel or restarting the desktop app must not replay a previous capture. Test lost acknowledgements, app absent, expired telemetry, double clicks, hotkey overlap and a sim closing during the countdown. Include a visual check for stray panels in the saved image.

## 5. Diagnostics

Replace scattered prints and the hard-coded AppData file with Python queue-based logging, rotation (5 MiB × 4 files), UTC timestamps and levels. Record app/build, platform, provider, session and job IDs, connection transitions, sample age, queue delay, export duration, format, dimensions, retries and actionable errors. Deduplicate repeated disconnect notices. Capture unhandled main and worker exceptions, including windowed builds. Fall back to a bounded in-memory log if the disk is unwritable.

Offer **Open logs**, **Run self-test** and **Export diagnostics**. The self-test checks a real provider load, folder access, a temporary tagged image and metadata readback. Distinguish a missing component from a simulator that is simply closed. Default logs omit coordinates, user paths, Game DVR identifiers and filenames. Redact exception text too. Let users inspect the report before saving it locally. Never include screenshots or upload automatically.

## 6. Installers and releases

**Resolve distribution inputs first.** Confirm the project's intended license and add the correct file and third-party notices. The [current SimConnect package](https://pypi.org/project/SimConnect/) declares AGPL-3.0 and [Qt for Python](https://doc.qt.io/qtforpython-6/) has multiple licensing options. Review those terms and the SDK runtime before deciding which binaries to redistribute. Never assume the README's MIT line covers all dependencies.

Use `pyproject.toml` for direct requirements, locked build/test groups and platform-specific dependencies. Use one version from package metadata for UI, Windows version resources, installer, tag verification and asset names. Build with [PyInstaller on each native OS](https://pyinstaller.org/en/stable/). Once a verified release is available, stop tracking generated binaries in `dist/`. Keep prior releases accessible and leave Git history intact.

### Simulator detection and component selection

Run the same component picker **during installation** and later under **Settings → Manage add-ons**. The Windows installer invokes it as a setup step. Include a setup assistant alongside the app in the DMG and a Linux installer that runs the same picker before completing app and desktop entry installation. Keep the AppImage and ZIP usable without installing any add-on.

1. **Discover.** Check known locations only, never scan entire drives. Treat every hit as a candidate. Display the simulator, version, edition, resolved path, installed add-on version and validation result. Offer separate checkboxes per valid install, including side-by-side copies, **Browse**, **Rescan**, and **Desktop only**. Remember selections on upgrades. Never modify an unselected simulator.
2. **MSFS on Windows.** Check Store and Steam profile locations for [MSFS 2020](https://flightsimulator.zendesk.com/hc/en-us/articles/7058492594588-How-to-install-mods-in-Microsoft-Flight-Simulator-2020) and [MSFS 2024](https://flightsimulator.zendesk.com/hc/en-us/articles/17046732768796-3rd-party-add-ons-and-Community-folder). Read `InstalledPackagesPath` from `UserCfg.opt` where available and prefer the configured Community folder over a default. Verify the path and allow the user to select a relocated Community folder. Never edit that configuration. Put the built package under `Community/geoshottr-toolbar/` with `manifest.json` and `layout.json` directly inside.
3. **X-Plane on all three OSes.** Read [Laminar's installation list](https://developer.x-plane.com/article/how-to-programmatically-locate-x-plane-9-or-10/) and the [X-Plane 12 list](https://wiki.newsky.app/basics/simulators) — `x-plane_install_11.txt` and `x-plane_install_12.txt` under Windows Local AppData, macOS `~/Library/Preferences` or Linux `~/.x-plane`. Check known Steam libraries as a fallback. Validate every root against platform-specific executable/app and Resources layout, ignore stale entries, and deduplicate resolved paths. Install the [platform plugin](https://developer.x-plane.com/article/building-and-installing-plugins/) under `Resources/plugins/GeoShottr/`. Pair each instance with its own Output folder.
4. **Review and apply.** Show the exact destinations before copying. Check permissions, ownership and running simulators. Offer to skip or defer a locked component. Stage then verify package contents and hashes, keep a record of installed files per target, roll back failed component changes and summarize results. Tell the pilot when to restart the simulator and where to find the panel.
5. **Repair and uninstall.** Revalidate paths on every run. Remove only GeoShottr-owned, unchanged files, preserving other add-ons, modified files, screenshots and preferences. Handle moved installations, symlinks, missing drives, path collisions and independent component upgrades. Never delete a whole Community, plugins or Output directory.

**Local discovery check.** A read-only probe found an MSFS 2024 Store configuration with an existing Community directory and an X-Plane 12 list entry with no matching plugins directory. The latter must not count as a working installation. Reproduce this case with temporary directory fixtures, along with zero installs, Steam, custom locations, duplicate paths, two versions together, read-only paths, locked files and interrupted upgrades.

| Target | Proposed package | Clean-machine check |
| --- | --- | --- |
| Windows x64 | Per-user [Inno Setup](https://jrsoftware.org/inno-setup/documentation/topic_setup_privilegesrequired.htm) installer with stable app ID, Start menu entry, optional startup and uninstaller. Also ship a portable ZIP with `GeoShottr.exe`, runtime folder and notices from the same build. | Launch extracted EXE without Python or the SDK installed. Test install, in-place upgrade, portable launch and uninstall. Preserve screenshots and preferences. |
| macOS, X-Plane only | Drag-to-Applications DMG with a signed, [notarized](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) app for public release. Test Apple silicon and Intel separately. | Verify first launch, Output folder access, menu bar and removal. State signing limitations on test builds. |
| Linux x86-64, X-Plane only | [AppImage](https://docs.appimage.org/reference/best-practices.html) plus a portable archive for systems without suitable AppImage support. Optional desktop entry. | Test a documented baseline distribution, X11 and Wayland, and a GNOME session without a tray. |

### GitHub Actions

1. **`.github/workflows/ci.yml`** on pull requests and pushes. Run lint, type checks, unit, fake provider, metadata readback and headless UI tests across three OSes. Smoke-test a packaged app with `--self-test`. Keep privileged Windows SDK and signing jobs off untrusted pull requests.
2. **`.github/workflows/release.yml`** on pushed `v*` tags. Validate semantic version and equality with package metadata. Support manual build-only rehearsals. Require green tests for the exact commit. Use [pinned actions and minimum permissions](https://docs.github.com/en/actions/reference/security/secure-use). Only the publish job receives `contents: write`.
3. Build once per OS and architecture. Compile and validate the matching toolbar or plugin payloads, stamp the same app and protocol versions, and test component selection in disposable simulator trees. Sign the Windows EXE when credentials are available, build the installer from those same files, sign the installer, and zip the portable directory. Complete macOS app and plugin signing, notarization and stapling before hashing. Never label an unsigned build as signed.
4. Collect final artifacts, extract the portable ZIP into a clean directory, run its self-test and verify its EXE matches the staged EXE. Generate `SHA256SUMS.txt` for the final downloadable binaries and archives. Compute the extracted EXE digest separately. Use the same manifest data for a **SHA-256** table in the release body with one full 64-character value per filename, including a clearly labelled inner EXE. Exclude the checksum file from its own manifest.
5. Assemble highlights, supported versions, known limitations and the hash table into `notes.md`. Use [GitHub CLI](https://cli.github.com/manual/gh_release_create) with `--verify-tag --draft --notes-file notes.md` and attach the ZIP, installer, other tested packages and manifest. Download draft assets, recompute hashes, compare notes and manifest, then publish. Mark prerelease tags appropriately. Abort on mismatches or an existing published tag. Leave a failed draft unpublished.

Example asset names are `GeoShottr-2.0.0-windows-x64.zip` and `GeoShottr-2.0.0-windows-x64-setup.exe`. A user can [verify the ZIP](https://learn.microsoft.com/powershell/module/microsoft.powershell.utility/get-filehash) before extraction with `Get-FileHash .\GeoShottr-2.0.0-windows-x64.zip -Algorithm SHA256`. Include that one line in the release notes. Hashes verify the downloaded bytes. Publisher signing is a separate check.

## 7. README and art direction

Keep the public page short enough to reach **Download** and **How to use it** on the first screen of a laptop. Move developer setup, platform troubleshooting and detailed format tests to linked documents.

**Hero choice.** Use the original MSFS 2024 capture from **24 December, 6:02:13 PM**. Frame the blue horizon, windshield pillar and amber panel in a wide 3:1 crop. Put an off-white GeoShottr wordmark in the dark sky on the left, a small viewfinder mark beside it and a restrained coordinate caption drawn from the matching JPEG. Leave the horizon unbroken. Avoid tiny feature lists, pasted badges, invented scenery and decorative HUD overlays. The October 1, 11:06:15 AM view of New York Harbor makes a good recognizable in-app example. The December 24, 4:35:45 PM wing view is the alternate.

Take the cockpit framing cue from the [MSFS community challenge](https://forums.flightsimulator.com/t/official-weekly-dev-update-screenshot-challenge-cockpits/451038) and the emphasis on remembering a place from [Flighty Passport](https://flighty.com/passport) and [Volanta](https://volanta.app/premium/). Use the project's own photography and original typography. Export a metadata-stripped, sRGB banner around 1920 × 640, inspect at 900 and 360 CSS pixels, and include meaningful alt text. Keep the full source photos out of Git. The marketing crop is independent of the app's lossless export.

**Proposed page order**

1. Banner and one line of copy — *GeoShottr saves your flight sim screenshots with the aircraft's location, so you can find them on a map later.*
2. **Download GeoShottr** linking to [the latest release](https://github.com/teezyyoxo/GeoShottr/releases/latest), with installer and portable options. Show [latest version](https://img.shields.io/github/v/release/teezyyoxo/GeoShottr) and [release downloads](https://img.shields.io/github/downloads/teezyyoxo/GeoShottr/total) after the first published release. [Shields counts asset downloads](https://shields.io/badges/git-hub-downloads-all-assets-all-releases), including repeat downloads and non-app assets. Avoid presenting that number as users.
3. **Three steps** — Choose your simulator, optional in-flight panel and screenshot folder. Take a screenshot as usual or use the panel. Open the copy in `Geotagged`.
4. One real screenshot beside the same shot on a map. Show which app and file format were tested. Add a short note recommending the JPEG companion if a photo library ignores PNG location.
5. Compact compatibility table with stable and beta labels, then links to help, changelog, license and source setup. Remove outdated installation paths, the roadmap and stale claims only as the corresponding features ship.

## Release checklist

- [ ] **Images.** Every lossless fixture retains identical pixels, bit depth, color and image chunks. Independent EXIF reads pass. Compare PNG and JPEG imports into Apple Photos, Google Photos and Windows Photos individually. Record app/OS version, import route, map pin and altitude where shown. Never infer PNG support from a JPEG demonstration.
- [ ] **Timing.** Aircraft position tracks the tested capture within the documented sample window. No stale positions after reconnects, and no duplicate saves from rapid captures, renames or nested outputs. Logging errors cannot terminate capture.
- [ ] **Windows.** Confirm Game Bar, NVIDIA and direct shortcuts on MSFS 2020 and 2024 separately. Test no sim, menu, flight, alt-tab, pause, key repeat, rebind and exit. The key must work normally outside the sim. Check native-size image and correct monitor.
- [ ] **X-Plane.** Track 11 and 12 separately for Windows, macOS and Linux. Require a live report for each supported combination, including custom in-sim bindings and restart. Document unknowns and keep any remaining combinations in preview.
- [ ] **Add-ons.** Exercise desktop only, MSFS only, X-Plane only and both, including a stale detection record. Verify a single clean capture from each in-flight control, accurate acknowledgement, no offline replay, repair and selective removal without disturbing another add-on.
- [ ] **Usability.** Check keyboard-only navigation, high DPI, light/dark, missing tray, missing folders, permission denial, clear recovery, migration and graceful shutdown during a write.
- [ ] **Release.** Rehearse install, upgrade, uninstall and ZIP extraction without development dependencies. Test a deliberately mismatched version and a changed artifact. Both must prevent publication. Verify the final draft's downloads, badge destinations, hashes, icon and notes before publishing.

**Rollout.** Keep the existing 1.8.0 originals and exports intact. Offer the Windows preview first, then platform-specific X-Plane betas as builds pass offline tests. Enable stable labels only for verified combinations. Keep the preceding verified installer and portable archive available for rollback.

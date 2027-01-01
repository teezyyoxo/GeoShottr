![GeoShottr · cockpit at dusk over the Ohio Valley](images/hero.jpg)

[![Latest release](https://img.shields.io/github/v/release/teezyyoxo/GeoShottr?include_prereleases&color=18586a&label=latest)](https://github.com/teezyyoxo/GeoShottr/releases)
[![Release downloads](https://img.shields.io/github/downloads/teezyyoxo/GeoShottr/total?color=c27324&label=downloads)](https://github.com/teezyyoxo/GeoShottr/releases)
[![License](https://img.shields.io/badge/license-MIT-455567)](LICENSE)

GeoShottr saves a copy of your flight sim screenshot with the aircraft’s location and altitude. Find that coastline on a map later, right down to the turn you took over the harbor.

**[Download the Windows preview](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.0.0-dev1)** · [Setup and help](docs/GUIDE.md) · [What’s new](CHANGELOG.md)

The **2.0.0-dev1** preview is available for Windows x64. Extract the ZIP and run the installer. The 1.x app uses a different workflow.

## Your first flight

1. **Choose your simulators.** Click **Scan for simulators**. Check the editions you fly and any in-flight toolbars or plugins you’d like to use. Manage them later in **Settings → Toolbar**.
2. **Pick your folders.** Select which screenshot folders to monitor and where to save tagged copies. **Finish** creates the destination if needed and opens the main window.
3. **Take a shot.** Wait for *Ready*, then use your usual screenshot key or the in-flight panel. Follow the flight on the desktop map as you climb.
4. **Open Gallery.** Search by place or filename, including older photos in your Geotagged folders. Select **Edit photo** to start editing.

![GeoShottr showing a flight over New York Harbor with the capture location, altitude and export controls](images/desktop.png)

Prefer a photo library that reads GPS from JPEGs? Choose **PNG + JPG** to keep the lossless copy and save a JPEG alongside it. [See the earlier JPEG example](examples/example%201%20%28with%20GPS%20data%29.jpg) and [its map in Apple Photos](examples/iOS-Photos-app-example.PNG).

## After landing

**In development for 2.1** · Pick **Automatic folders** to keep each flight together, even on a short hop without a flight plan. Prefer to choose the shots yourself? Open **Flights** after landing. The [flight guide](docs/GUIDE.md#flight-folders) covers SimBrief, missing airport codes, and older screenshots.

![GeoShottr Gallery showing twelve flight simulator screenshots over New York, New Jersey and Connecticut](images/gallery.png)

**New in 2.0.0-dev2** · Double-click to view the full-resolution file. Browse with **←** and **→**, choose **100%** to inspect fine detail, or click **Edit** to make adjustments. In dev1, double-click opens the editor.

**In 2.1**, try six film looks on your own photo or use **Retouch → Remove MSFS toolbar handle** to clean up the top of the frame. The [brush tools](docs/GUIDE.md#film-and-retouching-in-21) work offline.

Crop the frame, bring up cockpit shadows or try a film fade. Drag **Compare** across the photo to see the difference. **Save edits** keeps your adjustments locally. **Export** creates a PNG, JPEG or WebP with your choice of size and location data. Your original stays untouched.

Use **Back to GeoShottr** or press **Esc** in Gallery to return to the main window.

## In the cockpit

| Simulator | Desktop | In-flight controls |
| --- | --- | --- |
| Microsoft Flight Simulator 2020 | Windows x64 | 2020 toolbar or **Ctrl + Shift + G** with the sim in front |
| Microsoft Flight Simulator 2024 | Windows x64 | 2024 toolbar or **Ctrl + Shift + G** with the sim in front |
| X-Plane 11 and 12 | Windows, Linux x64 and macOS | **Plugins → GeoShottr** or X-Plane’s screenshot key |

In-flight panels and X-Plane support are experimental. You can skip the panels and use a monitored folder.

<!-- capture-notes -->
> [!IMPORTANT]
> **MSFS direct capture** saves the window at its output resolution. Rendering at 8K and displaying at 4K gives you a 4K screenshot. PNG export has been tested through 8K. Live 8K capture still needs flight testing.
>
> **HDR capture is experimental.** With Windows HDR enabled, choose **PNG** for a 16-bit HDR image. JPEGs and desktop previews use SDR. Use an HDR-aware viewer to check highlights. Live HDR capture still needs testing on an HDR display.
<!-- /capture-notes -->

Place names are approximate. Check the metadata before sharing. Tagged photos include simulated coordinates and, from 2.1, aircraft registration and any available flight number.

[Report a problem](https://github.com/teezyyoxo/GeoShottr/issues) · [Preview test results](docs/VALIDATION.md) · [Build from source](docs/BUILD.md) · [Credits and map data](THIRD_PARTY.md) · [License](LICENSE)

## FAQ

**How many files does one screenshot create?**

| Capture method | PNG | PNG + JPG | JPEG |
| --- | --- | --- | --- |
| GeoShottr shortcut or MSFS toolbar | 1 tagged PNG | 2 tagged files | 1 tagged JPEG |
| Game Bar or another monitored PNG source | Original + tagged PNG | Original + 2 tagged files | Original + tagged JPEG |

**Can I keep using my usual screenshot key?**

Yes. Add the folder it saves to under **Settings → Folders**. GeoShottr’s own MSFS shortcut only works during a live flight with the sim in front. Change it or clear it under **Settings → Capture**.

**Will my photos show up on a map?**

GeoShottr embeds the aircraft’s coordinates. If your photo app ignores PNG location data, try the JPEG from **PNG + JPG**.

**Can I save my preferred setup?**

In **Settings**, check **Save as my defaults** and click **Save**. Use **Load my defaults** to bring it back, or select **General → Start each session with my defaults**.

**Can I undo edits after restarting?**

Yes. **Original** previews the source. **Revert to original** resets the edit and you can undo that too. If you leave the editor with unsaved work, you can save it, keep editing or discard changes back to your last save. Keep the original file and your GeoShottr profile. [More about versions and backups](docs/GUIDE.md#gallery-and-editing).

**Where can I change folders, appearance and updates?**

Replay the tour or choose a font and theme in **Settings → General**. Change folders under **Folders**. Under **Updates**, check manually, get notified or let GeoShottr download a stable release and install it when you quit.

**Where do I find my build ID?**

Open **Settings → About** for the version, six-character build ID and GitHub link. Use **Copy details** when reporting a problem.

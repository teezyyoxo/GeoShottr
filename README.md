![GeoShottr · cockpit at dusk over the Ohio Valley](images/hero.jpg)

[![Latest release](https://img.shields.io/github/v/release/teezyyoxo/GeoShottr?include_prereleases&color=18586a&label=latest)](https://github.com/teezyyoxo/GeoShottr/releases)
[![Release downloads](https://img.shields.io/github/downloads/teezyyoxo/GeoShottr/total?color=c27324&label=downloads)](https://github.com/teezyyoxo/GeoShottr/releases)
[![License](https://img.shields.io/badge/license-MIT-455567)](LICENSE)

GeoShottr saves a copy of your flight sim screenshot with the aircraft’s location and altitude. Find that coastline on a map later, right down to the turn you took over the harbor.

**[Download the Windows preview](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.0.0-dev1)** · [Setup and help](docs/GUIDE.md) · [What’s new](CHANGELOG.md)

The Windows x64 download is **2.0.0-dev1**. Extract the ZIP and run the installer. The screenshots below show **2.1.0-dev1** build `p3fand`. The new viewer, flight folders and JPEG captions are in the development build.

## Your first flight

1. **Choose your simulators.** Click **Scan for simulators**. Check the editions you fly and any in-flight toolbars or plugins you’d like to use. Manage them later in **Settings → Toolbar**.
2. **Pick your folders.** Select which screenshot folders to monitor and where to save tagged copies. **Finish** creates the destination if needed and opens the main window.
3. **Take a shot.** Wait for *Ready*, then use your usual screenshot key or the in-flight panel. Follow the flight on the desktop map as you climb.
4. **Open Gallery.** Search by place, filename, tail number or flight. You can browse older Geotagged folders too.

![GeoShottr over New York City with coordinates, altitude, a sample flight number and the capture shortcut](images/desktop.png)

Use the sidebar button beside **Gallery** to hide or show **Capture settings**. GeoShottr remembers your choice. The dashboard above uses a saved flight sim screenshot with an example connection, registration and flight number.

## Apple Photos

Choose **PNG + JPG** and sync the **JPEG** to your Photos library. The PNG keeps the lossless image, including HDR when available. Choose **JPEG** if you only want the copy for Photos. Existing installations keep their saved format.

GeoShottr embeds the aircraft’s coordinates and altitude in the file. New JPEGs also carry a caption with the available place name, coordinates and altitude in feet and meters. On iPhone or iPad, swipe up on a photo. On Mac, open **Info** or **Map**. [Apple’s location guide](https://support.apple.com/guide/personal-safety/manage-location-metadata-in-photos-ips0d7a5df82/web) explains how to find the pin.

Photos decides which fields to display. Caption import and numeric altitude still need confirmation on Apple devices. [See an earlier GeoShottr JPEG](examples/example%201%20%28with%20GPS%20data%29.jpg) and [its map in Apple Photos](examples/iOS-Photos-app-example.PNG).

## After landing

In **Settings → Flights**, choose **Automatic folders** to keep a flight’s screenshots together, even on a short hop without a flight plan. Prefer to choose the shots yourself? Open **Flights** after landing. You can also connect SimBrief with your username or Pilot ID. [How flight folders work](docs/GUIDE.md#flight-folders)

![Six flight simulator photos in Gallery, each framed like a film negative with a place, coordinates and altitude](images/gallery.png)

Double-click to view the full-resolution file. Browse with **←** and **→**, choose **100%** to inspect fine detail, or click **Edit** to make adjustments. Use **Back to GeoShottr** or **Esc** in Gallery to return to the dashboard.

## In the editor

Crop the frame, lift the cockpit shadows or preview six film looks. See the thin white line above the wing? **Retouch → Remove MSFS toolbar handle** can clean it up. The [brush tools](docs/GUIDE.md#film-and-retouching-in-21) work offline.

![GeoShottr’s film presets previewed beside a wing in pink evening clouds](images/editor.png)

Drag **Compare** across the photo to see the difference. **Save edits** keeps your adjustments locally. **Export** creates a PNG, JPEG or WebP with your choice of size and location data. Your original stays untouched.

## In the cockpit

| Simulator | Desktop | In-flight controls |
| --- | --- | --- |
| Microsoft Flight Simulator 2020 | Windows x64 | 2020 toolbar or **Ctrl + Shift + G** with the sim in front |
| Microsoft Flight Simulator 2024 | Windows x64 | 2024 toolbar or **Ctrl + Shift + G** with the sim in front |
| X-Plane 11 and 12 | Windows, Linux x64 and macOS | **Plugins → GeoShottr** or X-Plane’s screenshot key |

In-flight panels and X-Plane support are experimental. You can skip the panels and use a monitored folder. Set X-Plane’s shortcut in its keyboard settings, then record the same keys in **Settings → Capture** to display them on the dashboard.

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

**Why is my photo missing from the map?**

Sync the tagged JPEG from your output folder. For an edit, choose **JPEG** and leave **Keep EXIF** checked. A transfer that strips location data will also remove the map pin. [More about Apple Photos](docs/GUIDE.md#apple-photos)

**Can I save my preferred setup?**

In **Settings**, check **Save as my defaults** and click **Save**. Use **Load my defaults** to bring it back, or select **General → Start each session with my defaults**.

**Can I undo edits after restarting?**

Yes. **Original** previews the source. **Revert to original** resets the edit and you can undo that too. If you leave the editor with unsaved work, you can save it, keep editing or discard changes back to your last save. Keep the original file and your GeoShottr profile. [More about versions and backups](docs/GUIDE.md#gallery-and-editing).

**Where can I change folders, appearance and updates?**

Replay the tour or choose a font and theme in **Settings → General**. Change folders under **Folders**. Under **Updates**, check manually, get notified or let GeoShottr download a stable release and install it when you quit.

**Where do I find my build ID?**

Open **Settings → About** for the version, six-character build ID and GitHub link. Use **Copy details** when reporting a problem.

# Flying with GeoShottr

## Set up the desktop

The [2.1.0-dev2 preview](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.1.0-dev2) is **Windows x64**, build `q7ar6m`. Download one package. If upgrading, choose **••• → Quit** in the old app first. Close the simulator before installing or changing an add-on. Leave GeoShottr running on the same computer while flying.

- **Windows installer** — Run `GeoShottr-2.1.0-dev2-windows-x64-setup.exe` and leave **Set up GeoShottr and choose simulator add-ons** checked. To update a previous installation, use its existing folder. Open **Settings → Toolbar** to check for add-on updates.
- **Windows portable** — Extract all of `GeoShottr-2.1.0-dev2-windows-x64.zip` into a new folder. Keep `GeoShottr.exe` beside `_internal` and launch it there. The portable and installed versions share your local profile. Quit one before starting the other.

These Windows previews are unsigned. To check either download, run `Get-FileHash -Algorithm SHA256 .\filename` in PowerShell with the downloaded file’s name. Compare it with the matching entry in the release notes or `SHA256SUMS.txt`.

### X-Plane on other platforms

The following options apply to [packages built from source](BUILD.md).

- **macOS** — Choose the DMG for your Mac. Drag GeoShottr into Applications and open **Choose simulator add-ons** on the disk image, or use **Settings → Toolbar** in the app. The preview needs macOS flight testing. A build without Apple notarization may be blocked.
- **Linux** — Give the AppImage execute permission and open it. Alternatively, extract the tar archive and run `sh install.sh` in the GeoShottr folder for a per-user install, desktop launcher and X-Plane picker. For portable use, launch `./GeoShottr` directly. A desktop without a tray keeps the window accessible.

### First run

1. Choose **Scan for simulators** to start discovery, or **Add manually** to point to a custom installation. Enable each edition separately. Windows distinguishes Microsoft Flight Simulator 2020 from Microsoft Flight Simulator 2024. All three platforms support X-Plane 11 and 12. Choose a toolbar or plugin beside each edition if you want one. Leave all simulators unchecked for Gallery only.
2. Select the folders to **monitor** for screenshots from Game Bar, X-Plane or other capture tools. GeoShottr adds the aircraft position to a copy and leaves each original in place. The MSFS shortcut and toolbar save directly to your destination. The X-Plane plugin uses the simulator’s **Output** folder for the original. Choose a separate destination for tagged shots and Gallery exports. The suggested folder is **Pictures → GeoShottr**.
3. Choose the format and altitude units, then click **Finish**. A new profile suggests **PNG + JPEG**. Upgrades keep your current format. GeoShottr creates the destination if needed, installs the selected add-ons and opens the main window. Return using the Windows system tray, macOS menu bar or a supported Linux desktop panel. Without a tray, reopen the app from its launcher.

Open **••• → Settings** beside **Gallery** to manage your preferences. Select **Folders** to change the monitored folders or output location. Use the button at the far right to hide or show **Capture settings**. Your choice persists across launches. A SimBrief status and refresh button appear only after you configure an account.

### Change the displayed shortcut

Click **Change…** below the keycaps, press the new combination and select **Save**. **Cancel** leaves the current keys alone. **Clear** followed by **Save** removes the shortcut. The button stays available so you can set it again.

- **Microsoft Flight Simulator** uses the same shortcut for both editions. Use Ctrl, Alt or Shift with a letter, number or F1–F11. Saving a different shortcut reconnects GeoShottr without restarting the simulator. Wait for **Ready** before capturing. If direct capture is disabled, enable it in **Settings → Capture** first.
- **X-Plane** controls its own bindings. Change the shortcut in **X-Plane → Settings → Keyboard** and record the same combination in GeoShottr to update the dashboard for that edition.

If you start each session with personal defaults, save those defaults again in Settings to include the new shortcut.

Replay the tour from **Settings → General → Run setup tour**. You can adjust individual folders and filename filters in **Settings → Folders**. Use a specific filter for a folder shared with other games. The importer can read numbered screenshot paths from a 1.x `.env` file and leaves the file in place.

### How the add-on choices work

- **Install toolbar** or **Install plugin** appears when the add-on is missing. Check it to install it on **Finish**. Leave it unchecked to use desktop capture alone.
- **Use installed toolbar** or **Use installed plugin** connects the existing add-on. Uncheck it and finish setup to disconnect it. Its icon or menu can still appear in the simulator. You can reconnect it later without reinstalling. To remove a managed copy, close the simulator and choose **Settings → Toolbar → Remove selected**.
- **Add manually** shows common paths for your operating system and simulator. Choose **Use path**, paste a path or browse, then choose **Select folder**. For [MSFS 2020](https://flightsimulator.zendesk.com/hc/en-us/articles/7058492594588-How-to-install-mods-in-Microsoft-Flight-Simulator-2020), choose **Community**. For [MSFS 2024](https://flightsimulator.zendesk.com/hc/en-us/articles/17046732768796-3rd-party-add-ons-and-Community-folder), GeoShottr prefers [Community2024](https://docs.flightsimulator.com/msfs2024/retail/devmode/menus/tools_info/virtual-file-system/virtual-file-system-information/) when available and keeps an existing toolbar in place. For [X-Plane](https://www.x-plane.com/manuals/desktop/), select the main installation folder containing the app and **Resources/plugins**.

Monitoring ignores existing files at startup. It skips shots without a fresh position or when a shared folder has more than one possible flight. Select a specific simulator for each folder to avoid ambiguity. Run one edition of each simulator at a time.

## Gallery and editing

Open **Gallery** from the app or tray, even with the simulator closed. It includes your output, previous output folders and older **Geotagged** directories under monitored folders. **Browse** opens another library for this session. Filter by place or filename.

Double-click a photo or press **Enter** on a selected tile to view the file at full resolution. The viewer shows the saved file, including any edits baked into an export. The editor keeps your separate adjustments and undo history. Viewing alone changes neither the file nor its history.

The viewer shows the place, latitude, longitude and available altitude below the photo. Tiles round coordinates to three decimal places. Hover over a tile or open the viewer to see five. Select a photo to use **Open folder** or **Edit photo** at the top. The altitude follows **Feet** or **Meters**. For older GeoShottr JPEGs with the original simulator and camera tags and no altitude reference, Gallery reads the stored number as feet. This leaves the file untouched.

| Viewer control | Action |
| --- | --- |
| **←** and **→** | Browse the current results in Gallery order. |
| **Fit** or **F** | See the whole photo. This is the initial view. |
| **100%** or **1** | Show one image pixel per physical display pixel. Drag to pan. Double-click a detail to zoom in or double-click again to fit. |
| **Edit** or **E** | Open the displayed photo in the editor. **Edit photo** in Gallery goes there directly. |
| **Gallery** or **Esc** | Return to the grid with the last photo selected. |

On Windows, GeoShottr HDR PNGs display in HDR when supported and enabled. **HDR → SDR** means the viewer is showing a tone-mapped copy on screen. The file stays in HDR.

Choose **Gallery** in the editor to return to the grid. From the grid, **Back to GeoShottr**, **Esc** or the window’s close button brings the main window forward, even if you started in the tray.

- **Save edits** (Ctrl+S or ⌘S) saves the current photo’s adjustments and undo history locally. You can switch between photos without a prompt. GeoShottr keeps drafts as you work, including after an unexpected shutdown.
- **Gallery**, **Esc** and closing the editor ask about unsaved edits once, across all photos in that session. **Keep editing** returns to your work. **Discard changes** restores each affected photo’s last saved edit, including its undo and redo history. It leaves originals and exported copies alone. Saving or undoing back to the saved appearance clears the prompt.
- Choose a look or import a 3D `.cube` LUT. Adjust intensity, exposure, highlights, shadows, color, film fade, clarity and vignette. The RGB histogram follows the preview.
- Choose a crop ratio, click **Crop**, drag a rectangle and click **Apply**. **Clear** removes the crop. Drag the **Compare** divider to check your adjustments at the same crop. **Original** shows the full untouched image.
- **Undo** and **Redo** work across launches. **Revert to original** adds a reset to the history. Undo restores your previous edit. Each edited export has its own history linked to the same original. You can edit the export without changing the parent. Changes stay in Gallery until you export a new file.
- **Export** makes a new copy. A successful PNG, JPEG or WebP export also saves the current adjustments. Choose a maximum long edge and whether to keep EXIF and GPS. Set WebP quality to 100 for lossless compression. Edits use 8-bit SDR, including edits of tone-mapped HDR sources. **Untouched original** copies the exact source with its metadata and dynamic range, leaving any edits unsaved.

GeoShottr keeps the original and up to 100 edit steps in each timeline. Back up the original photo, any exported versions and the profile’s **edits** and **luts** directories. On Windows the profile is in `%LOCALAPPDATA%\GeoShottr`. The history records the source path and fingerprint, without storing a backup of the image. If a linked original moves, use **Locate original** on its version and select the matching file. Moving edited files to another drive, changing their timestamps or clearing the profile can break their links. A copy sent to someone else does not include your edit history.

### Film and retouching in 2.1

Each thumbnail fills a numbered film frame, with the location, coordinates and altitude underneath when available. Gallery centers and crops thumbnails to fit. Double-click a photo to see the entire image without the film frame. The frame appears only in the grid.

Open **Edit photo → Film** to see six previews of the current photo. Try **Daylight 100** for a natural sky, **Amber 200** for a sunset or **Tungsten 800** for city lights. Adjust **Intensity** or choose **Clear look**. Under **Develop → Effects**, **Grain** adds texture and **Halation** adds a warm glow around bright areas.

Open **Retouch** to clean up a distraction. All repairs run on your computer without AI, uploads or a subscription.

- **Remove MSFS toolbar handle** looks for the pale line and triangle near the top center. Check the result at **100%**. It works best against sky and clouds. If the handle crosses a sharp edge or the detector misses it, try **Clone**.
- **Heal** blends in surrounding colors. Brush a little beyond the object you want to hide. For a straight line, click one endpoint and **Shift-click** the other.
- **Clone** copies pixels from a clean area. Click to sample, then brush over the distraction. **Alt-click** or choose **Set source** to sample again.
- **Show mask** highlights the area covered by your strokes. **Erase** brushes the retouching away. **Clear retouch** removes all repairs while keeping the crop and color adjustments.
- Adjust brush size in source pixels, feather and opacity. Scroll over the photo to zoom, right-drag to pan and choose **Fit** to see the whole crop.

Every completed stroke can be undone, even after reopening the photo. Repairs follow the original image when you change the crop. The mask overlay stays out of exports. To save a finished photo, use **Export**.

## Flight Folders

Choose a mode on the second setup screen or under **Settings → Flights**.

- **Review manually** is the default. Captures go to the usual output folder. Open **Flights** to pick a session, correct the suggested airport codes and aircraft details, check the photos you want, and copy them into a new folder. The files you started with stay where they are.
- **Automatic folders** sends each new capture directly to a dated route folder, such as `KFFC → KPDK · 2026-12-24 1635`. There is no extra flat copy. An incomplete route can start with **Unknown arrival**. A confirmed arrival updates the folder once exports and Gallery are closed. GeoShottr leaves the folder in place if you add other files, change the folder, or the operating system prevents the rename.
- **Off** skips new session records. Previously saved sessions remain available. You can still group PNG and JPEG files from Gallery.

**General aviation** works offline. Open GeoShottr before taxi and keep the sim connected on the ground for at least 20 seconds after landing. The app uses ground status, distance, field elevation and the [OurAirports index](https://ourairports.com/data/) to suggest airports. It can miss off-airport landings or a departure if you connect in midair. A short touch-and-go stays in the same flight. Aircraft changes, long gaps and large position jumps can start a new flight.

Open **Flights** to enter a registration or route for the current session. **Use for current flight** affects subsequent photos. **Start new flight** separates another leg, including a turnaround before takeoff. After a restart you can review previously saved flights. Use **Gallery → Group Flight** to copy selected screenshots into one flight folder. GeoShottr suggests sessions based on file times, starting a new one after a gap of more than 90 minutes. Choose **All visible** to combine shots from multiple sessions. Confirm your choices before copying. This copies saved images, so export an edit first if you want the edited pixels.

### Registration and flight number

The main view shows the aircraft details. Look in the full-resolution viewer, or search the filmstrip by registration, flight number, airport folder, place or filename. New tagged photos use EXIF UserComment, with XPKeywords as a fallback to preserve an existing comment. A missing registration uses the optional fallback in Settings or reads **Unknown**. A flight number is only added when supplied. Older files do not acquire new metadata until you make a flight copy. Turn off metadata on an edited export to omit these details and GPS.

### SimBrief

In **Settings → Flights** or **SimBrief and tail number** in setup, enter your **Username** (Navigraph alias), numeric **Pilot ID** or both. When both are present, GeoShottr sends only the Pilot ID. Use **Test connection**, then save. Both fields stay in local settings, separate from your personal defaults.

GeoShottr requests [your latest dispatch](https://developers.navigraph.com/docs/simbrief/fetching-ofp-data) over HTTPS on startup, when the capture engine restarts and when you press the refresh icon. Screenshots and position data stay on your computer. Choose **Disconnect** and save to clear both fields and stop requests.

The main screen shows the route returned by SimBrief. Online means the latest request succeeded. The plan can still be for another flight. GeoShottr only matches a recent plan automatically with supporting evidence from the simulator. Confirm a plan manually with **Use SimBrief** in Flights. A detected landing can replace a planned airport after a diversion. Session records in the local profile's `flights` directory contain capture paths, start time, simulator, aircraft and route details. There is no saved continuous GPS track.

## Live map

The desktop switches to **Live map** on a fresh connection. Select **Recent captures** to review the session. The map draws nearby towns, land and a short track from offline data. Ground speed and direction are estimates from successive positions. Zoom responds to speed and altitude. The track clears on disconnect. This view is for flight simulation.

## Updates

Open **Settings → Updates**. Manual checks are the default. Choose notifications or automatic updates and save to enable checks at startup and daily. Checks contact GitHub for the latest stable release. Downloads are checked for the expected package, size and SHA-256. A matching stable version can replace its development preview.

Installation starts on **Quit** after the capture workers stop. Closing to the tray keeps the app running. Cancel a staged update from the Updates tab. Windows runs per-user Setup, leaving portable folders unchanged. Open the installed copy from Start afterward. Use a writable installed app on macOS, or an AppImage or per-user installation on Linux. Recheck simulator add-ons separately from **Settings → Toolbar** with the simulator closed.

## Capture

**Microsoft Flight Simulator 2020 and Microsoft Flight Simulator 2024** — Keep using Game Bar or your existing PNG capture tool. You can also set a combination under **Capture**. The default is **Ctrl + Shift + G**. The direct shortcut uses SimConnect and arms only when GeoShottr is monitoring a live flight with MSFS in front. Check for conflicts in MSFS.

**Resolution and HDR** — By default the shortcut and toolbar capture the MSFS window at its output size. If the sim renders at 8K and outputs 4K you get a 4K screenshot. Live 8K and HDR capture are experimental. In Window mode, Windows HDR on the sim’s display selects a 16-bit HDR PNG (BT.2100 PQ). JPEGs and the app preview are tone-mapped for SDR. Choose PNG or PNG + JPG to keep HDR and use an HDR-aware viewer. If capture fails, keep the window on one display and try again, or monitor a folder for PNGs.

**Files saved** — Window capture keeps only tagged files. PNG and JPEG each save one. PNG + JPG saves two. Native MSFS 2024 capture and external tools such as Game Bar keep their original too. Leave external shortcuts separate from GeoShottr’s to avoid triggering both.

The optional **GeoShottr** toolbar panel shows the position and last result. Choose a short delay, take a screenshot or pause tagging. Keep MSFS in front until capture finishes. The panel needs local connections enabled under **Capture** and uses port 38735. If you see an empty panel, try opening the desktop first and reopening the panel. Folder capture works independently.

**X-Plane** — Select the installation’s **Output** folder. Choose **Take Screenshot** in X-Plane’s keyboard settings to change its screenshot key. The optional **Plugins → GeoShottr** menu offers a small panel, capture and pause commands. These can be bound through X-Plane too. Keep the desktop UDP setting in sync with the simulator’s port, normally 49000. The optional plugin uses port 49736. Both connections stay on this computer.

To see keycaps on the dashboard, record the same shortcut for each enabled X-Plane edition under **Settings → Capture**. This is a display preference. X-Plane controls the binding. The recorder recognizes Command, Option and Control on macOS and Super on Linux.

### Native MSFS 2024 capture

On Windows, open **Settings → Experimental → Capture Type → Change…**. **Window** always carries the **GeoShottr default** badge, even if you save a different personal default. Select a mode to see how to take the shot, which files you’ll get with your current format, when GPS is recorded, and what to expect from HDR and ReShade. Click **Apply**, then **Save**. **No simulator restart is needed to change capture methods.** GeoShottr reconnects to the flight. Restart MSFS after installing or updating the Community toolbar add-on. The shortcut also works without the toolbar. MSFS 2020 keeps using Window capture.

**Native · Current view** sends the simulator’s [CAPTURE_SCREENSHOT command](https://docs.flightsimulator.com/msfs2024/retail/programming-apis/key-events/miscellaneous-events/) when you press the GeoShottr shortcut or use the toolbar. GeoShottr looks for one new BMP in your Windows Pictures folder or Documents\Pictures for 12 seconds. Avoid saving other BMPs there during the request. It uses the position at the request, keeps the BMP and exports a tagged copy. The event offers no size or UI controls. If your simulator produces no file, try DevMode or Window. GeoShottr reports the failure without substituting a window capture.

**Native · DevMode PNG** lets you use [the simulator’s screenshot tool](https://docs.flightsimulator.com/msfs2024/retail/devmode/menus/tools/) for an 8K image without the simulator UI.

1. Choose the required size and a separate folder for the untagged source PNG. The default is **Pictures → MSFS 2024 Screenshots**. GeoShottr creates it on Save. Keep it separate from the output folder and the other monitored folders.
2. Enable [Developer Mode](https://docs.flightsimulator.com/msfs2024/retail/devmode/developer-mode/) in MSFS 2024. In a live flight, press your GeoShottr shortcut or choose **Prepare 8K PNG** in the toolbar. Wait for any toolbar delay to finish.
3. In the simulator’s **Tools → Screenshot** menu, choose **8K** and the option without UI. Save one PNG under a new name in the source folder within 90 seconds. The game window may resize or flicker for a few seconds.
4. Check Gallery for **7680 × 4320**. GeoShottr matches the position near file creation, checks the size and exports a tagged copy. It also supports 2K and 4K checks. **Original** accepts any size. GeoShottr never upscales. Only MSFS can hide the UI, so check the image itself. A size mismatch, multiple new files, a flight change or missing GPS can prevent tagging. The source stays intact.

**ReShade and HDR** — Native output may be saved before [ReShade applies its effects](https://reshade.me/forum/general-discussion/4762-screenshots-probleme). It can still include the simulator’s own post-processing. Window capture may include ReShade. For predictable results, save a PNG with ReShade’s own screenshot key and monitor that folder in GeoShottr. Native HDR and the exact ReShade result need testing with your simulator and preset.

## Your defaults

GeoShottr remembers your last settings. To keep a separate preset, check **Save as my defaults** and select **Save**. This replaces any previous preset. **Load my defaults** brings those values back for review. Apply with **Save** or discard with **Cancel**. **General → Start each session with my defaults** applies the preset every time you launch GeoShottr. Launch at login and the choice to load the preset stay separate.

**Settings → About** shows your version and six-character build ID. Use **Copy details** for a bug report or **View on GitHub** to visit the project.

## Find the location

The aircraft’s GPS coordinates and altitude above or below mean sea level are in EXIF. The **Feet / Meters** control changes the display only. EXIF altitude always uses meters.

**Metadata → Add an offline place name** uses the bundled [GeoNames](https://www.geonames.org/) and [Natural Earth](https://www.naturalearthdata.com/) data. Expect a nearby town or city, a country in a remote area, or a named sea or ocean. Labels are estimates, especially near borders and coasts. Turning this off skips the place lookup. GPS and the other enabled caption fields remain. GeoShottr fills an empty Windows title with the place name and preserves existing third-party descriptions.

The PNG option preserves the compressed image. An incoming JPEG stays a JPEG and keeps its compressed pixels. Converting a PNG to a JPEG is lossy. Use **PNG + JPG** if you need both. If a file already contains GPS, GeoShottr skips it unless you turn on replacement for new copies.

### Apple Photos

1. Under **Settings → Capture**, choose **PNG + JPEG** or **JPEG only**. If you already have a tagged shot, open the editor and choose **Export → JPEG** with **Keep EXIF** enabled.
2. Import the tagged **.jpg** from the output folder into your Photos library. If you use iCloud Photos, let the new file sync. Keep the PNG separately if you want the lossless image. The JPEG is full-size SDR unless you resized it in the editor.
3. On iPhone or iPad, swipe up or tap **Info**. On Mac, open **Info** for a photo or browse **Map**. See [Apple’s guide to location metadata](https://support.apple.com/guide/personal-safety/manage-location-metadata-in-photos-ips0d7a5df82/web).

GeoShottr writes EXIF coordinates, altitude in meters with an above or below sea level reference, and UTC GPS time. The EXIF description and JPEG [IPTC and XMP captions](https://iptc.org/std/photometadata/specification/IPTC-PhotoMetadata-2024.1.html) put the flight number, route, aircraft, registration, place, coordinates, altitude and simulator on separate lines. Missing fields are skipped. A matching SimBrief dispatch can supply the route and aircraft. Edits use the details saved with the photo. Retagging a JPEG preserves existing third-party descriptions and Photoshop or XMP data.

In **Settings → Experimental**, check **Make**, **Model**, both or neither. A checked but empty Make uses the simulator family. The **1.x preset** pairs that with “iPhone 19 Pro Max”. Enter up to 80 printable ASCII characters per field. The previews use a sample flight and illustrate how different apps may display a JPEG. They do not connect to any photo library.

With **Add a flight caption** on, click **Customize…**. Type your own text and click a detail to insert it at the cursor. For example, `Above {place} at {feet}` becomes “Above Atlanta, GA at 10,000 ft”. Put optional details on separate lines. If a detail is missing, the entire line is skipped. The preview uses a sample flight. Click **Apply**, then **Save** in Settings. **Restore default** returns to the original eight lines. The camera preset leaves your caption alone.

Turning captions off keeps your template in Settings and still saves GPS. With captions on, the photo includes the template so edits can retain it and flight folders can update the route. Treat all template text as public, even on skipped lines. Removing a detail from the caption does not remove its separate metadata. For a private copy, uncheck **Keep EXIF** when exporting an edit.

Photos uses the embedded GPS position for its map and may choose a different local place name. The fields visible in Info depend on the Apple software and import method. If a caption is missing, the map can still work. Check altitude on Windows in **Properties → Details → GPS**. On Mac you can inspect the file in [Preview → Tools → Show Location Info](https://support.apple.com/guide/preview/prvw19865/mac).

GeoShottr 1.x saved altitude in feet. For recognized 1.x files, exporting an edit or making a flight copy converts that field to meters. **Untouched original** keeps the exact old file.

**Sharing** — A JPEG caption can reveal the position even if another app removes GPS. To share without either, export an edited copy with **Keep EXIF** unchecked. The Game DVR option only removes those text fields from new PNG copies.

## Maintenance

- **Settings → Toolbar** checks installed files against the package. Use **Check again** to refresh. For a manual install choose the simulator and **Browse for folder**, select its Community2024 folder (MSFS 2024), Community folder (MSFS 2020) or X-Plane root, then choose **Install**. The action changes to **Update**, **Reinstall**, or **Repair** for an existing add-on. Hover over a shortened path to see it in full, or use the copy button. Review the simulator, toolbar or plugin version and destination. Click **Cancel** to leave files unchanged. Confirmed file changes apply immediately, even if you cancel other settings. For a missing installation, reconnect its drive or select the right path. Use **Remove selected** before discarding a portable installation. Locally changed files stay in place. Windows interactive uninstall offers the same choice. Silent installs and uninstalls skip add-ons.
- **Pause** stops new jobs. Closing the window can leave the app in the tray. Choose **Quit** to disconnect. Clearing recent shots clears only the window’s history.
- **More → Diagnostics** checks the app and reports recent activity. Review it before exporting. No report is uploaded. If an export failed, check free space and permissions and retry the last failed export from a monitored folder. Retries use its original position.
- **Reporting a flight test** — Include simulator build, operating system, processor, screenshot method, expected and observed location and altitude units. Try the ground, an airborne shot, a delayed shot with the panel hidden and a shot after reconnecting. Mention whether the location appeared in your photo app and which format you used. Share only the parts of the diagnostic report you’re comfortable posting.

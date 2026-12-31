# Flying with GeoShottr

## Set up the desktop

Close the simulator before installing or changing an add-on. Leave GeoShottr running on the same computer while flying.

- **Windows** — Extract the installer ZIP, run Setup and leave **Set up GeoShottr and choose simulator add-ons** checked. If using a portable archive, extract the entire folder and open GeoShottr.exe. Keep the adjoining `_internal` folder.
- **macOS** — Choose the DMG for your Mac. Drag GeoShottr into Applications and open **Choose simulator add-ons** on the disk image, or use **Add-ons** in the app. The preview needs macOS flight testing. A build without Apple notarization may be blocked.
- **Linux** — Give the AppImage execute permission and open it. Alternatively, extract the tar archive and run `sh install.sh` in the GeoShottr folder for a per-user install, desktop launcher and X-Plane picker. For portable use, launch `./GeoShottr` directly. A desktop without a tray keeps the window accessible.

### First run

1. Choose **Scan for simulators** to start discovery, or **Add manually** to point to a custom installation. Enable each edition separately. Windows distinguishes Microsoft Flight Simulator (2020) from Microsoft Flight Simulator 2024. All three platforms support X-Plane 11 and 12. Choose a toolbar or plugin beside each edition if you want one. Leave all simulators unchecked for Gallery only.
2. Select the folders to **monitor** for screenshots from Game Bar, X-Plane or other capture tools. GeoShottr adds the aircraft position to a copy and leaves each original in place. The MSFS shortcut and toolbar save directly to your destination. The X-Plane plugin uses the simulator’s **Output** folder for the original. Choose a separate destination for tagged shots and Gallery exports. The suggested folder is **Pictures → GeoShottr**.
3. Choose the format and altitude units, then click **Finish**. GeoShottr creates the destination if needed, installs the selected add-ons and opens the main window. Return using the Windows system tray, macOS menu bar or a supported Linux desktop panel. Without a tray, reopen the app from its launcher.

Replay the tour from **Settings → General → Run setup tour**. You can adjust individual folders and filename filters in **Settings → Folders**. Use a specific filter for a folder shared with other games. The importer can read numbered screenshot paths from a 1.x `.env` file and leaves the file in place.

### How the add-on choices work

- **Install toolbar** or **Install plugin** appears when the add-on is missing. Check it to install it on **Finish**. Leave it unchecked to use desktop capture alone.
- **Use installed toolbar** or **Use installed plugin** connects the existing add-on. Uncheck it and finish setup to disconnect it. Its icon or menu can still appear in the simulator. You can reconnect it later without reinstalling. To remove a managed copy, close the simulator and choose **Add-ons → Remove selected**.
- **Add manually** shows common paths for your operating system and simulator. Choose **Use path**, paste a path or browse, then choose **Select folder**. For [MSFS 2020](https://flightsimulator.zendesk.com/hc/en-us/articles/7058492594588-How-to-install-mods-in-Microsoft-Flight-Simulator-2020), choose **Community**. For [MSFS 2024](https://flightsimulator.zendesk.com/hc/en-us/articles/17046732768796-3rd-party-add-ons-and-Community-folder), GeoShottr prefers [Community2024](https://docs.flightsimulator.com/msfs2024/retail/devmode/menus/tools_info/virtual-file-system/virtual-file-system-information/) when available and keeps an existing toolbar in place. For [X-Plane](https://www.x-plane.com/manuals/desktop/), select the main installation folder containing the app and **Resources/plugins**.

Monitoring ignores existing files at startup. It skips shots without a fresh position or when a shared folder has more than one possible flight. Select a specific simulator for each folder to avoid ambiguity. Run one edition of each simulator at a time.

## Gallery and editing

Open **Gallery** from the app or tray, even with the simulator closed. It includes your output, previous output folders and older **Geotagged** directories under monitored folders. **Browse** opens another library for this session. Filter by place or filename and double-click a shot. Choose **Gallery** in the editor to return to your photos. **Back to GeoShottr**, **Esc** or the Gallery window’s close button brings the main window forward, even if you started in the tray.

- Choose a look or import a 3D `.cube` LUT. Adjust intensity, exposure, highlights, shadows, color, film fade, clarity and vignette. The RGB histogram follows the preview.
- Choose a crop ratio, click **Crop**, drag a rectangle and click **Apply**. **Clear** removes the crop. Drag the **Compare** divider to check your adjustments at the same crop. **Original** shows the full untouched image.
- **Undo** and **Redo** work across launches. **Revert to original** adds a reset to the history. Undo restores your previous edit. Each edited export has its own history linked to the same original. You can edit the export without changing the parent. Changes stay in Gallery until you export a new file.
- **Export** makes a new copy. Choose PNG, JPEG or WebP, a maximum long edge and whether to keep EXIF and GPS. Set WebP quality to 100 for lossless compression. Edits use 8-bit SDR, including edits of tone-mapped HDR sources. For an exact copy with all original metadata and dynamic range, choose **Untouched original**.

GeoShottr keeps the original and up to 100 edit steps in each timeline. Back up the original photo, any exported versions and the profile’s **edits** and **luts** directories. On Windows the profile is in `%LOCALAPPDATA%\GeoShottr`. The history records the source path and fingerprint, without storing a backup of the image. If a linked original moves, use **Locate original** on its version and select the matching file. Moving edited files to another drive, changing their timestamps or clearing the profile can break their links. A copy sent to someone else does not include your edit history.

## Live map

The desktop switches to **Live map** on a fresh connection. Select **Recent captures** to review the session. The map draws nearby towns, land and a short track from offline data. Ground speed and direction are estimates from successive positions. Zoom responds to speed and altitude. The track clears on disconnect. This view is for flight simulation.

## Updates

Open **Settings → Updates**. Manual checks are the default. Choose notifications or automatic updates and save to enable checks at startup and daily. Checks contact GitHub for the latest stable release. Downloads are checked for the expected package, size and SHA-256. A matching stable version can replace its development preview.

Installation starts on **Quit** after the capture workers stop. Closing to the tray keeps the app running. Cancel a staged update from the Updates tab. Windows runs per-user Setup, leaving portable folders unchanged. Open the installed copy from Start afterward. Use a writable installed app on macOS, or an AppImage or per-user installation on Linux. Recheck simulator add-ons separately from **Add-ons** with the simulator closed.

## Capture

**Microsoft Flight Simulator (2020) and Microsoft Flight Simulator 2024** — Keep using Game Bar or your existing PNG capture tool. You can also set a combination under **Capture**. The default is **Ctrl + Shift + G**. The direct shortcut uses SimConnect and arms only when GeoShottr is monitoring a live flight with MSFS in front. Check for conflicts in MSFS.

**Resolution and HDR** — The shortcut and toolbar capture the MSFS window at its output size. If the sim renders at 8K and outputs 4K you get a 4K screenshot. Live 8K and HDR capture are experimental. Windows HDR on the sim’s display selects a 16-bit HDR PNG (BT.2100 PQ). JPEGs and the app preview are tone-mapped for SDR. Choose PNG or PNG + JPG to keep HDR and use an HDR-aware viewer. If capture fails, keep the window on one display and try again, or monitor a folder for PNGs.

**Files saved** — Direct capture keeps only tagged files. PNG and JPEG each save one. PNG + JPG saves two. An external tool such as Game Bar keeps its own original in addition to these exports. Leave its shortcut separate from GeoShottr’s to avoid triggering both.

The optional **GeoShottr** toolbar panel shows the position and last result. Choose a short delay, take a screenshot or pause tagging. Keep MSFS in front until capture finishes. The panel needs local connections enabled under **Capture** and uses port 38735. If you see an empty panel, try opening the desktop first and reopening the panel. Folder capture works independently.

**X-Plane** — Select the installation’s **Output** folder. Choose **Take Screenshot** in X-Plane’s keyboard settings to change its screenshot key. The optional **Plugins → GeoShottr** menu offers a small panel, capture and pause commands. These can be bound through X-Plane too. Keep the desktop UDP setting in sync with the simulator’s port, normally 49000. The optional plugin uses port 49736. Both connections stay on this computer.

## Your defaults

GeoShottr remembers your last settings. To keep a separate preset, check **Save as my defaults** and select **Save**. This replaces any previous preset. **Load my defaults** brings those values back for review. Apply with **Save** or discard with **Cancel**. **General → Start each session with my defaults** applies the preset every time you launch GeoShottr. Launch at login and the choice to load the preset stay separate.

**Settings → About** shows your version and six-character build ID. Use **Copy details** for a bug report or **View on GitHub** to visit the project.

## Find the location

The aircraft’s GPS coordinates and altitude above or below mean sea level are in EXIF. The **Feet / Meters** control changes the display only. EXIF altitude always uses meters.

**Metadata → Add an offline place name** uses the bundled [GeoNames](https://www.geonames.org/) and [Natural Earth](https://www.naturalearthdata.com/) data. Expect a nearby town or city, a country in a remote area, or a named sea or ocean. Labels are estimates, especially near borders and coasts. Turn the option off to keep just GPS. GeoShottr fills an empty Windows title and, when the name uses ASCII, an empty image description. It leaves existing captions alone.

The PNG option preserves the compressed image. An incoming JPEG stays a JPEG and keeps its compressed pixels. Converting a PNG to a JPEG is lossy. Use **PNG + JPG** if you need both. If a file already contains GPS, GeoShottr skips it unless you turn on replacement for new copies.

**Sharing** — The Game DVR option removes those text fields from new PNG copies. Anyone with the copy can still read the location and any remaining metadata.

## Maintenance

- **Add-ons** checks installed files against the package. Use **Check again** to refresh. For a manual install choose the simulator and **Browse for folder**, select its Community2024 folder (MSFS 2024), Community folder (MSFS 2020) or X-Plane root, then choose **Install**. The action changes to **Update**, **Reinstall**, or **Repair** for an existing add-on. Hover over a shortened path to see it in full, or use the copy button. Review the destination before confirming. For a missing installation, reconnect its drive or select the right path. Use **Remove selected** before discarding a portable installation. Locally changed files stay in place. Windows interactive uninstall offers the same choice. Silent installs and uninstalls skip add-ons.
- **Pause** stops new jobs. Closing the window can leave the app in the tray. Choose **Quit** to disconnect. Clearing recent shots clears only the window’s history.
- **More → Diagnostics** checks the app and reports recent activity. Review it before exporting. No report is uploaded. If an export failed, check free space and permissions and retry the last failed export from a monitored folder. Retries use its original position.
- **Reporting a flight test** — Include simulator build, operating system, processor, screenshot method, expected and observed location and altitude units. Try the ground, an airborne shot, a delayed shot with the panel hidden and a shot after reconnecting. Mention whether the location appeared in your photo app and which format you used. Share only the parts of the diagnostic report you’re comfortable posting.

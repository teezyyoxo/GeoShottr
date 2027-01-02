# Changelog

## 2.1.0-dev2 · Dashboard shortcut

### Build `q7ar6m`

The dashboard now centers a larger **Capture shortcut** label and the keycaps in the sidebar. Click **Change…** beneath the keys to record a new MSFS shortcut or update the keys displayed for X-Plane.

See the [full 2.1.0-dev1 release notes](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.1.0-dev1) for the rest of the preview.

## 2.1.0-dev1 · Flight folders, filmstrip and native capture

### Build `mumxq3`

- [Windows x64 preview](https://github.com/teezyyoxo/GeoShottr/releases/tag/v2.1.0-dev1) with a per-user installer, a portable ZIP and SHA-256 checksums. Choose either download.
- Open Settings from **•••** next to Gallery. The far-right button toggles **Capture settings**. The duplicate Settings and folders button is gone.

#### Highlights since the first public preview

- Browse at full resolution with the arrow keys, organize flight folders with optional SimBrief data and edit photos with film presets and offline retouching. Restore saved edits or return to the original.
- Customize multiline flight captions and camera details in **Settings → Experimental**. Export a tagged JPEG for Apple Photos and keep a lossless PNG alongside it.
- Try **Native · Current view** or guided **Native · DevMode PNG** up to 8K in Microsoft Flight Simulator 2024. **Window** remains the GeoShottr default. [Capture instructions and limitations](docs/GUIDE.md#native-msfs-2024-capture)

### Build `4jzzwr`

- Label Window as the GeoShottr default in Capture Type and distinguish it from saved personal preferences.

### Build `66c9cb`

- Compare all three MSFS 2024 capture modes in Settings, show the selected shortcut and output files, and keep Window marked as the factory default.

### Build `4yfs6k`

- Give Capture Type its own Microsoft Flight Simulator 2024 section in Experimental and keep Settings the same size when switching tabs.

### Build `ce97r3`

- Add experimental Microsoft Flight Simulator 2024 native capture and guided DevMode PNG import up to 8K, including instructions for hiding simulator UI.

### Build `agqek5`

- Customize flight captions with a live preview and explain the GeoShottr 1.x camera preset on hover.

### Build `j8x3y6`

- Add multiline captions with the flight number, matched SimBrief route, aircraft, registration, location, altitude and full simulator name. Keep the capture details on edited copies.
- Add independent camera make, model and caption controls in Settings → Experimental, a GeoShottr 1.x preset and live previews for iOS, Windows, macOS, Linux and the command line.

### Build `fmdv9n`

- Fix the Windows installer warning. Ask about toolbar removal only during interactive uninstall and clear only this installation’s login entry. Check clean setup, upgrade and removal logs for hidden errors.

### Build `p3fand`

- Embed GPS, altitude, capture time and readable JPEG captions for Apple Photos. Correct recognized 1.x altitude on exported copies and suggest PNG + JPEG for new profiles.
- Show platform-specific shortcut keycaps and remember whether Capture settings is visible. Keep the original-photo reminder in the editor.
- Accept a SimBrief username, Pilot ID or both. Explain Flight Folders, hide inactive status labels and display flight numbers without a prefix.
- Refresh the dashboard, Gallery and editor screenshots.

### Build `6zrm79`

- Keep Pillow’s unused ImageMath components out of desktop packages and check for them during installer and release tests.

### Build `2fem75`

- Save edits locally and keep recoverable drafts while browsing. On editor exit, offer to save, keep editing or restore the last saved edits only when changes remain.

### Build `gd7mj7`

- Fit dropdowns to the selected text across the app, keep longer menu choices readable and align the setup and Settings controls.

### Build `uvd5b4`

- Move simulator management into Settings → Toolbar. Review each simulator, version and destination before installing, updating, repairing or removing files.

### Build `uyt5hm`

- Spell out Microsoft Flight Simulator 2020 and 2024 in the status, tray and capture settings. Keep the dot and full status centered on one line by sizing the minimum window width for the selected font.

### Build `du86bg`

- Show the active simulator edition in the header and tray while connecting, ready or paused. Match the shortcut hint to the running simulator.

### Build `hg3b8z`

- Center the status dot and message between the GeoShottr title and the Pause button. Keep the button the same size when it switches to Resume.

### Build `csssz4`

- Center the status dot and message on the window as it resizes. Use compact button icons when space is tight.

### Build `f8t3th`

- Keep the simulator status beside the GeoShottr title with a compact gap between the indicator and its text.

### Build `k8ypy7`

- Reduce the filmstrip lettering another 30% and lower its opacity from 75% to 67.5%.

### Build `z7dvty`

- Label the Gallery action Group Flight to match its single flight folder output.

### Build `f6uj5h`

- Reduce the size of the Gallery film lettering by 15% and set it to 75% opacity.

### Build `kwz8c5`

- Use upright amber camera date-stamp lettering for GEOSHOTTR 35 and the Gallery frame numbers.

### Build `5p2s6y`

- Join both film bands directly to each thumbnail. Keep film frames and thumbnail cropping in the Gallery grid only.

### Build `6m3gyg`

- Bring the perforated bands closer to each photo with a 2 px gap and a thinner border, keeping each film frame separate.

### Build `k8mfwg`

- Separate both perforated bands from the photo and add vertical space between Gallery rows.

### Build `592dhm`

- Give each Gallery photo its own 35 mm frame with separate top and bottom perforations and a clear gap between photos.

### Build `yeuup5`

- Rebuild Gallery as a continuous filmstrip and add six film profiles, brush masks, local healing, cloning and MSFS toolbar handle removal.

### Build `fttz59`

- Add offline flight grouping, optional SimBrief sync, EXIF aircraft details and a filmstrip Gallery with complete altitude labels.
- Choose automatic folders, manual review or no session tracking during setup and in Settings. Group older PNG and JPEG captures into dated route folders from Gallery.
- Show the most recent SimBrief route on the desktop with connection status and refresh. Support unplanned GA flights, diversions, circuits and missing registrations.
- Preserve location, original pixels and capture time when creating flight copies. Keep links to edited versions when a new flight folder gets its arrival code.

## 2.0.0-dev2 · Gallery viewer

### Build `r2mtj3`

- Move Open folder and Edit photo to the Gallery header, free up the bottom of the grid and tighten coordinate spacing on the tiles.

### Build `t6zr6v`

- Show place, coordinates and altitude on Gallery tiles, in the viewer and in Edit. Respect Feet or Meters and recognize older GeoShottr JPEGs that stored feet.

### Build `y9nzu9`

- Double-click a Gallery photo to view the full-resolution file. Browse filtered shots with Left and Right, inspect pixels at 100%, and choose Edit when ready.

## 2.0.0-dev1 · First public preview

### Build `5kh828`

- Distribute the Windows x64 installer in a ZIP for the first 2.0 development preview. The standalone flight test can import verified checks without replacing notes or flagged items.
- Fit the setup tour to its banner, simulator list and monitored folders. Explain how to reopen GeoShottr from the system tray, menu bar or desktop panel.

### Build `6txbsd`

- Show GeoShottr only in the notification area of the Windows walkthrough, simplify the taskbar and expand the flight checklist for setup, manual selection and toolbar choices.

### Build `jmh8ck`

- Explain how to install or disconnect each toolbar and plugin. Add platform-specific folder guidance and show the full GeoShottr tray menu in the Windows taskbar walkthrough.

### Build `n4fap7`

- Choose simulator editions and add-ons after an on-demand scan. Review individual monitor folders and output status, then open the main window with guidance for your desktop.

### Build `rq82v3`

- Return to the main window from Gallery with Back to GeoShottr, Esc or Close, including when opened from the tray. Expand the standalone test checklist and show Gallery in the README.

### Build `6t7c2t`

- Browse current and older screenshots by place or filename. Crop, compare, apply looks and 3D LUTs, adjust light and color, and export PNG, JPEG or WebP.
- Keep edits, undo and redo across restarts. Each exported version links to its original and can reconnect to a moved source.
- Choose watched and output folders in the setup tour. The suggested Pictures/GeoShottr folder is created on Finish. Select a font and color theme in Settings.
- Follow an offline desktop map that zooms with speed and altitude. Choose manual, notification or automatic stable release updates.
- Display 2.0.0-dev on preview builds and reserve 2.0.0 for the tagged release.

### Build `qsbwe2`

- Add experimental direct HDR capture for the MSFS shortcut and toolbar. Windows HDR produces 16-bit HDR PNGs, with tone-mapped SDR JPEGs and previews.
- Direct capture uses the output resolution. An 8K internal render displayed at 4K produces a 4K shot. Live HDR and 8K capture still need hardware testing.
- Save personal defaults, restore them in Settings or load them at launch. Settings opens on General. About shows the version, build ID and GitHub link.
- Add a screenshot FAQ and include the capture caveats in every generated release.

### Earlier preview changes

- Keep your original PNG pixels with GPS, corrected altitude in meters and an offline location label. Choose an optional JPEG copy for photo apps.
- Browse recent screenshots in a compact desktop window. Customize folders, filenames, export formats, units, shortcut, theme and tray behavior.
- Take a screenshot with the MSFS window in front, or keep using your usual screenshot key.
- Try the optional MSFS toolbar and X-Plane Plugins menu. Setup can detect installations, add or repair a panel and remove unchanged files later.
- Add experimental X-Plane 11 and 12 support on Windows, Linux and macOS.
- Check the self-test and rotating local logs, retry failed exports and verify downloads with SHA-256.


Version 1.8.0
- **Image conversion quality significantly improved.** PNG screenshots are now converted to JPEG in a single encoding pass using optimized Pillow settings (`quality=100`, `subsampling=0`, `progressive`). This prevents the quality loss previously caused by double-encoding and preserves finer UI details in screenshots.
- **Refactored resource path handling for PyInstaller builds.** Updated the `resource_path()` helper to safely detect bundled environments using `getattr(sys, "frozen", False)` and `sys._MEIPASS`, improving compatibility when running GeoShottr both from source and as a packaged executable.

Version 1.7.6
- Consolidated monitoring output: screenshot directories are listed once under a single header instead of repeating "Waiting for screenshots..." for each directory.
- Colorized the labels for clearer console output.
- Extracted monitor thread startup into `start_monitoring_thread()` for sanity, I guess.
- Added `CAMERA_MODEL` EXIF tag for converted JPEGs (sets Camera Model to "iPhone 19 Pro Max" by default -- because, why not?)
- Improved SimConnect telemetry handling: the monitor will handle I/O errors more gracefully and attempt reconnects instead of spamming the console with repeated low-level errors.
- Minor console output and formatting tweaks.

 Version 1.7.5
- Modified console output to use colorized labels for better readability. Further modifications to come.

 Version 1.7.4
- Improved telemetry reliability by retrying data requests up to 3 times with a short delay.
- Enhanced console logging for telemetry fetch attempts and error reporting.
- Maintained maximum JPEG quality when saving converted screenshots.
- Minor code cleanup and robustness improvements around EXIF metadata writing.

 Version 1.7.3
 - Fixed rare script crash when telemetry values are None.
 - Added safe formatting for missing GPS values.

 Version 1.7.2
 - Colorized error log label.

 Version 1.7.1
 - Added timeout for file write operations to avoid "image is truncated" errors.

 Version 1.7
 - Updated screenshot paths.
 - Corrected exit behavior (ctrl+c now works properly).
 - Prettified console output (just a little bit).

 Version 1.6.1.3
 - Updated executable to include the added debugging.

 Version 1.6.1.2 (hopefully this versioning makes sense by now)
 - Added some debugging; the actual operations are not running when the executable is run standalone.

 Version 1.5.1.2 (script v1.5 + executable v1.2)
 - Corrected path definition to images/icons and such for executable.
 - Added path for X-Plane screenshots to screenshot_dirs.

 Version 1.4.1.1 (script v1.4 + executable v1.1)
 - Attempted to fix issue of script not terminating with ctrl+c in console, but am getting nowhere. 
 - Both the script and executable both work beautifully as-is.
 - Onward and upward from here on out.

 Version 1.3a1.0 (script v1.3a + executable v1.0)
 - Adjusted the thread function call to main instead of one that is nonexistent.

 Version 1.3.1.0 (script v1.3 + executable v1.0 = en juntos "v1.3.1.0")
 - Added System Tray integration using PyStray.
 - Script now runs in a separate thread (for more herspers).
 - Right-click menu in the System Tray allows for graceful exit.
 - System Tray icon supports custom icons (icon_image var).

 Version 1.2.6
 - Restored normal operation -- script now writes EXIF data to the down-converted JPEG again. Sorry about breaking that!
 - Back to square one with handling Super Resolution screenshots. Oy vey...

 Version 1.2.5
 - Fixed processing of super-resolution screenshots to handle both large and standard images effectively.
 - Added validation for PNG and other image types when using OpenCV for super-resolution images.
 - Reworked error handling during image loading and EXIF data insertion to avoid unexpected script failures.

 Version 1.2.4
 - Super-Resolution Support: Added OpenCV handling for "super-resolution" screenshots (e.g., 5120x2880 from NVIDIA overlay).
 - Updated EXIF geotagging: Enhanced EXIF update with GPS data (latitude, longitude, altitude).
 - Fallback on missing data: Skips EXIF update if location data is missing.
 - Improved logging for image loading issues and skipped screenshots.

 Version 1.2.3.3
 - Removed one line of extraneous console output.

 Version 1.2.3.2
 - Removed EXIF loading, assuming no EXIF data initially (for screenshots).
 - Created EXIF data from scratch with GPS coordinates, altitude, and description.
 - Simplified handling of PNG to JPEG conversion with EXIF insertion.
 - Ensured smoother workflow for screenshots without EXIF data.
 - Realized that the EXIF standard uses DMS and there is no way to get around it. A custom EXIF field with the converted value would work, but... kinda pointless.

 Version 1.2.3.1
 - Reverted to a previously working version of the script.
 - Improved EXIF data handling, especially when EXIF data is missing in newly created JPEG files.
 - Simplified the conversion of PNG files to JPEG with proper EXIF metadata addition.
 - Enhanced error handling during EXIF saving process.

 Version 1.2.3
 - Added error handling when EXIF data is missing in newly created JPEG files.
 - Now the script creates an empty EXIF structure if none exists and adds GPS data.
 - Improved robustness against missing or incomplete EXIF data during the metadata update process.
 - Ensured that GPS data is correctly embedded in JPEG files even when EXIF metadata is initially absent.

 Version 1.2.2
 - Fixed issue where EXIF metadata was being applied to the original PNG file instead of the new JPEG.
 - Ensured that EXIF metadata is updated only for the new JPEG file after PNG conversion.
 - Improved error handling for metadata saving to avoid issues with missing or invalid files.
 - Updated the script to handle PNG files with GPS data more effectively, preserving the original metadata.

 Version 1.2.1
 - Added decimal degree format for GPS coordinates in EXIF metadata (Latitude: 33.894074, Longitude: 141.540572).
 - Updated the script to handle GPS data in decimal format, making it compatible with modern mapping tools.
 - Fixed KeyboardInterrupt handling to allow graceful script termination when manually stopped.
 - Continued support for PNG to JPEG conversion, preserving EXIF metadata with decimal GPS values.

 Version 1.2.0
 - Improved GPS coordinate format by switching to decimal degrees for latitude and longitude in EXIF metadata.
 - Updated `create_gps_info` function to store GPS data in decimal degrees format, making it more compatible with modern tools.
 - Enhanced compatibility for iOS and mapping software that can read decimal degrees.
 - Ensured EXIF data now includes more easily accessible numeric latitude and longitude values (e.g., Latitude: 33.990744, Longitude: 141.216428).
 - Continued support for PNG to JPEG conversion, preserving metadata.

 Version 1.1.9
 - Integrated piexif for handling EXIF metadata in JPEG files.
 - Updated EXIF data handling to include proper GPS location and altitude information in JPEG files.
 - Ensured PNG to JPEG conversion maintains EXIF data.
 - Improved error handling for metadata saving.

 Version 1.1.8
 - Learned how to correctly comment things out in Python lol.

 Version 1.1.7:
 - Corrected the issue where the geo data wasn't being written to JPEG files.
 - Explicitly used `piexif` to insert EXIF metadata into JPEG files after conversion.
 - Updated the Description field to properly format GPS data for PNG files.
 - Ensured both PNG and JPEG files have location data (longitude, latitude, altitude) embedded.

 Version 1.1.6:
 - Fixed the issue where geo data failed to be written to the new JPEG files.
 - Improved handling of PNG-to-JPEG conversion and metadata embedding.
 - Updated Description field formatting for both PNG and JPEG files to use the correct structure.
 - Ensured EXIF metadata is properly saved to the new JPEG files after conversion from PNG.

 Version 1.1.5:
 - Fixed issue where PNG files were not properly converted to JPEG.
 - Added functionality to save converted JPEGs in a subfolder named `Geotagged`.
 - Corrected handling of EXIF data to ensure GPS information is embedded in the new JPEG files.
 - Implemented graceful handling of `KeyboardInterrupt` to exit the script without printing stack traces.
 - Improved error messages for better troubleshooting and user feedback.

 Version 1.1.4:
 - The script now handles KeyboardInterrupt to exit cleanly without printing stack traces.
 - Addressed the issue where PNG files failed to save due to broken metadata. Now, location data is embedded as a custom text chunk under the `Description` field.
 - Cleaned up the code for better handling of PNG metadata saving.

 Version 1.1.3:
 - Fixed issue with broken PNG file when trying to write EXIF metadata.
 - Switched to embedding GPS data in custom text chunks (using the `Description` field) for PNG files.
 - Ensured that PNG files' integrity is preserved by avoiding direct modification of EXIF data, which is not native to PNG format.
 - Added fallback handling for storing GPS data in a format compatible with PNG metadata.
 - Improved error handling for cases where the image format is not supported or the file is corrupted.

 Version 1.1.2:
 - Fixed issue with GPS EXIF metadata not being correctly written to PNG files.
 - Manually mapped GPS data to the proper EXIF tags using the correct `GPSTAGS` values.
 - Improved handling for missing GPSInfo tag in EXIF and added more comprehensive error messages.
 - Ensured that GPS data is added properly even if the EXIF metadata doesn't initially contain a GPS tag.

 Version 1.1.1:
 - Fixed issue where GPS data was not correctly added to the EXIF metadata.
 - Updated EXIF handling to ensure GPS metadata is written under the correct tag (`GPSInfo`).
 - Added better error handling for missing EXIF tags and issues during save operation.
 - Ensured that only valid GPS keys are used in the EXIF data.

 Version 1.1.0:
 - Added support for monitoring multiple directories.
 - Limited file processing to `.png` files containing "Microsoft Flight Simulator" in their names.
 - Updated dynamic logging to print the actual monitored directories.
 - Prints the full path and location data when a new screenshot is detected.

 Version 1.0.0:
 - Initial release.
 - Connects to MSFS using SimConnect.
 - Retrieves latitude, longitude, and altitude data.
 - Monitors a specified folder for new screenshots.
 - Adds location data to screenshot EXIF metadata.
   

# Third-party software

The MIT license covers GeoShottr's own code. Bundled third-party libraries and simulator SDK components retain their respective licenses. Microsoft and Laminar Research do not sponsor GeoShottr.

- [Zalando Sans](https://github.com/zalando/sans) is bundled under the [SIL Open Font License 1.1](images/fonts/OFL.txt).
- The desktop uses unmodified, dynamically loaded [Qt, PySide6 and Shiboken](https://doc.qt.io/qtforpython-6/) under LGPLv3. See [Qt source archives](https://download.qt.io/archive/qt/) and [Qt for Python source](https://code.qt.io/cgit/pyside/pyside-setup.git/). You may replace shared libraries with compatible builds and debug those changes. Keep the runtime directory together with the executable.
- [Python](https://www.python.org/psf/license/), Pillow, piexif, psutil, watchdog and platformdirs provide the runtime. PyInstaller's [bootloader exception](https://pyinstaller.org/en/stable/license.html) applies.
- The Microsoft Flight Simulator add-on uses the official [SimConnect SDK](https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/SimConnect_SDK.htm). The SDK itself is not bundled. X-Plane SDK notices travel with the plugin.
- The offline airport index uses [OurAirports open data](https://ourairports.com/data/) released to the public domain without a guarantee of accuracy. Run `python scripts/airports.py airports.csv` with [the source CSV](https://davidmegginson.github.io/ourairports-data/airports.csv) to rebuild the bundled subset.
- Offline labels combine [GeoNames cities5000](https://www.geonames.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and [Natural Earth](https://www.naturalearthdata.com/) public domain geographic boundaries and marine regions. GeoShottr filters the cities, selects fields and converts the polygons into latitude bands. The data is provided without endorsement or guarantees of accuracy.
- Screenshot artwork depicts Microsoft Flight Simulator. All simulator and aircraft names belong to their respective owners.

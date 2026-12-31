#!/bin/sh
set -eu
app="/Applications/GeoShottr.app"
if [ ! -d "$app" ]; then app="$(dirname "$0")/GeoShottr.app"; fi
exec /usr/bin/open -a "$app" --args --setup

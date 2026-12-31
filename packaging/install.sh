#!/bin/sh
# Per-user install. Each upgrade gets its own directory. Never overwrite user files.
set -eu
cd "$(dirname "$0")"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
base="$data/geoshottr"
mkdir -p "$base" "$data/applications" "$data/icons/hicolor/256x256/apps"
dest=$(mktemp -d "$base/app.XXXXXXXX")
cp -a GeoShottr _internal "$dest/"
"$dest/GeoShottr" --self-test
cp geoshottr.png "$data/icons/hicolor/256x256/apps/geoshottr.png"
printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=GeoShottr' "Exec=\"$dest/GeoShottr\"" 'Icon=geoshottr' 'Terminal=false' 'Categories=Graphics;Photography;' > "$data/applications/geoshottr.desktop"
printf 'GeoShottr installed in %s\n' "$dest"
"$dest/GeoShottr" --setup &

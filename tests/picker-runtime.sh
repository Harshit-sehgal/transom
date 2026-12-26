#!/usr/bin/env bash
# A throwaway build of the picker and tray bridge against the same Wine release. Never publish this overlay.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
work=${1:?usage: picker-runtime.sh NEW_DIRECTORY}
mkdir -m 700 "$work"
work=$(realpath "$work")
rt=$work/runtime
"$here/scripts/fetch-stable" "$rt"
# shellcheck source=../wine/upstream.env disable=SC1091
. "$here/wine/upstream.env"
grep -Fx "wine_version=$WINE_VERSION" "$rt/BUILD-INFO" || {
  echo 'The reference and picker need matching Wine versions.' >&2
  exit 1
}
"$here/scripts/fetch-wine" --check "$work/src"
mkdir "$work/build"
cd "$work/build"
(
  cd ../src
  autoreconf -f
)
../src/configure --prefix=/opt/transom --enable-archs=x86_64,i386 --disable-tests --without-freetype --without-x
make -j"$(nproc)" dlls/comdlg32/all programs/explorer/all
for arch in i386-windows x86_64-windows; do
  cp "dlls/comdlg32/$arch/comdlg32.dll" "$rt/lib/wine/$arch/"
  cp "programs/explorer/$arch/explorer.exe" "$rt/lib/wine/$arch/"
done
cp dlls/comdlg32/comdlg32.so "$rt/lib/wine/x86_64-unix/"
# Remove inherited build claims. The combined files are for the private test only.
printf 'wine_version=%s\narch=x86_64\ndesktop_api=2\nnative_picker=1\ndesktop_tray=1\ntest_only=picker-and-tray\n' "$WINE_VERSION" > "$rt/BUILD-INFO"

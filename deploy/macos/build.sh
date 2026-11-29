#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/../.."
if [[ "$(uname -s)" != Darwin ]]; then
    echo "Build on macOS." >&2
    exit 1
fi

python="${PYTHON:-python3}"
version="$("$python" -c 'from goalcal import __version__; print(__version__)')"
arch="$("$python" -c 'import platform; print(platform.machine())')"
if [[ "$arch" != "$(uname -m)" ]]; then
    echo "Use a Python interpreter that matches the build machine architecture." >&2
    exit 1
fi
if ! "$python" -c 'import sysconfig; target = sysconfig.get_config_var("MACOSX_DEPLOYMENT_TARGET"); raise SystemExit(bool(target and float(target) > 14.0))'; then
    echo "Use a Python runtime built for macOS 14.0 or earlier." >&2
    exit 1
fi
if [[ -n "${GOALCAL_NOTARY_PROFILE:-}" && -z "${GOALCAL_SIGN_IDENTITY:-}" ]]; then
    echo "Notarization requires GOALCAL_SIGN_IDENTITY." >&2
    exit 1
fi
export MACOSX_DEPLOYMENT_TARGET=14.0

out="$PWD/var/macos"
export PYINSTALLER_CONFIG_DIR="$out/pyinstaller-cache"
release="$out/release"
mkdir -p "$release"
stage="$(mktemp -d "$out/staging.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/GoalCal.app"
iconset="$out/GoalCal.iconset"
mkdir -p "$app/Contents/"{MacOS,Resources,PlugIns} "$iconset"

npm --prefix frontend run build
"$python" -m PyInstaller --noconfirm --distpath "$out/frozen" --workpath "$out/work" deploy/macos/backend.spec
ditto "$out/frozen/GoalCalBackend.app" "$app/Contents/PlugIns/GoalCalBackend.app"

swiftc -O -target "$arch-apple-macos${MACOSX_DEPLOYMENT_TARGET}" \
    -module-cache-path "$out/swift-cache" deploy/macos/GoalCal.swift -o "$app/Contents/MacOS/GoalCal"
cp deploy/macos/Info.plist "$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" -c "Set :CFBundleVersion $version" "$app/Contents/Info.plist"
for size in 16 32 128 256 512; do
    source_icon=docs/brand/goalcal-icon-light-1024.png
    sips -z "$size" "$size" "$source_icon" --out "$iconset/icon_${size}x${size}.png" >/dev/null
    double_size=$((size * 2))
    sips -z "$double_size" "$double_size" "$source_icon" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o "$app/Contents/Resources/GoalCal.icns"

find "$app" -type f \( -name '*.so' -o -name '*.dylib' -o -name Python -o -name GoalCalBackend \) -print0 |
    while IFS= read -r -d '' binary; do
        if ! xcrun vtool -arch "$arch" -show-build "$binary" | awk '$1 == "minos" && $2 + 0 > 14.0 { exit 1 }'; then
            echo "Binary is incompatible with macOS 14.0: $binary" >&2
            exit 1
        fi
    done

if [[ -n "${GOALCAL_SIGN_IDENTITY:-}" ]]; then
    codesign --force --options runtime --timestamp --sign "$GOALCAL_SIGN_IDENTITY" "$app"
else
    codesign --force --sign - "$app"
fi
codesign --verify --deep --strict "$app"
"$python" deploy/macos/smoke.py "$app/Contents/PlugIns/GoalCalBackend.app/Contents/MacOS/GoalCalBackend"

ln -sfn /Applications "$stage/Applications"
image="$release/GoalCal-$version-macos-$arch.dmg"
hdiutil create -ov -volname GoalCal -srcfolder "$stage" -format UDZO -fs HFS+ "$image"
if [[ -n "${GOALCAL_SIGN_IDENTITY:-}" ]]; then
    codesign --force --timestamp --sign "$GOALCAL_SIGN_IDENTITY" "$image"
fi
if [[ -n "${GOALCAL_NOTARY_PROFILE:-}" ]]; then
    xcrun notarytool submit "$image" --keychain-profile "$GOALCAL_NOTARY_PROFILE" --wait
    xcrun stapler staple "$image"
    xcrun stapler validate "$image"
fi
(cd "$release" && shasum -a 256 "$(basename "$image")" > "$(basename "$image").sha256")
echo "$image"

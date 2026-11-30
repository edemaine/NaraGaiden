#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

mkdir -p build
build_dir=$(mktemp -d "$PWD/build/ipa.XXXXXX")
trap 'rm -rf -- "$build_dir"' EXIT

xcodebuild -project NaraGaiden.xcodeproj \
  -scheme NaraGaidenExtensionExtension -configuration Release \
  -destination 'generic/platform=iOS' -derivedDataPath "$build_dir/DerivedData" \
  -allowProvisioningUpdates build

mkdir "$build_dir/Payload"
ditto "$build_dir/DerivedData/Build/Products/Release-iphoneos/NaraGaiden.app" \
  "$build_dir/Payload/NaraGaiden.app"
ditto -c -k --keepParent "$build_dir/Payload" "$build_dir/NaraGaiden.ipa"

ipa="$PWD/NaraGaiden.ipa"
mv -f "$build_dir/NaraGaiden.ipa" "$ipa"
printf 'Built %s\n' "$ipa"
open -R "$ipa"

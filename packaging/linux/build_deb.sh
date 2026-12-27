#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-2.2.0}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BUNDLE_DIR="$ROOT/dist/Meridian"
STAGE_DIR="$ROOT/build/deb-stage"
OUT_DEB="$ROOT/release/meridian_${VERSION}_amd64.deb"

if [ ! -f "$BUNDLE_DIR/Meridian" ]; then
  echo "ERROR: $BUNDLE_DIR/Meridian not found. Run PyInstaller first." >&2
  exit 1
fi

rm -rf "$STAGE_DIR"
mkdir -p \
  "$STAGE_DIR/DEBIAN" \
  "$STAGE_DIR/opt/meridian" \
  "$STAGE_DIR/usr/bin" \
  "$STAGE_DIR/usr/share/applications" \
  "$STAGE_DIR/usr/share/icons/hicolor/512x512/apps" \
  "$STAGE_DIR/usr/share/icons/hicolor/256x256/apps" \
  "$ROOT/release"

cp -a "$BUNDLE_DIR/." "$STAGE_DIR/opt/meridian/"
chmod +x "$STAGE_DIR/opt/meridian/Meridian"

cat > "$STAGE_DIR/usr/bin/meridian" <<'WRAP'
#!/usr/bin/env bash
exec /opt/meridian/Meridian "$@"
WRAP
chmod 0755 "$STAGE_DIR/usr/bin/meridian"

cp "$ROOT/packaging/linux/meridian.desktop" "$STAGE_DIR/usr/share/applications/meridian.desktop"
cp "$ROOT/packaging/assets/meridian.png" "$STAGE_DIR/usr/share/icons/hicolor/512x512/apps/meridian.png"
cp "$ROOT/packaging/assets/meridian-256.png" "$STAGE_DIR/usr/share/icons/hicolor/256x256/apps/meridian.png"

INSTALLED_KB="$(du -sk "$STAGE_DIR/opt/meridian" | awk '{print $1}')"

cat > "$STAGE_DIR/DEBIAN/control" <<CTRL
Package: meridian-academic-os
Version: ${VERSION}
Section: education
Priority: optional
Architecture: amd64
Installed-Size: ${INSTALLED_KB}
Depends: libc6, libstdc++6, libgcc-s1, ca-certificates
Recommends: chromium | chromium-browser | google-chrome-stable | firefox
Maintainer: ARTESHMAN <alimoghaddam5966@gmail.com>
Homepage: https://github.com/ARTESHMAN/meridian-academic-os
Description: Meridian — AI Academic Operating System for AUT Moodle
 Desktop application bundling FastAPI, Google OR-Tools CP-SAT optimizer,
 read-only courses.aut.ac.ir SSO sync, interactive calendar, and AI assistant.
CTRL

cat > "$STAGE_DIR/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
POST
chmod 0755 "$STAGE_DIR/DEBIAN/postinst"

dpkg-deb --root-owner-group --build "$STAGE_DIR" "$OUT_DEB"
echo "Built Debian package: $OUT_DEB"
dpkg-deb --info "$OUT_DEB"

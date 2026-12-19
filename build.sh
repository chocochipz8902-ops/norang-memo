#!/bin/bash
# 우분투 설치 파일(.deb)을 만든다.
set -e
cd "$(dirname "$0")"
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' norang_memo.py)
R=$(mktemp -d)/root
install -Dm755 norang_memo.py "$R/usr/bin/norang-memo"
install -Dm644 norang-memo.desktop "$R/usr/share/applications/norang-memo.desktop"
install -Dm644 norang-memo.svg "$R/usr/share/icons/hicolor/scalable/apps/norang-memo.svg"
mkdir -p "$R/DEBIAN" pkg
cat > "$R/DEBIAN/control" <<C
Package: norang-memo
Version: $V
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0
Recommends: xwayland, fonts-nanum
Maintainer: Norang Memo <norang-memo@example.com>
Description: Foldable sticky notes for the desktop
 Yellow notes that fold with a double click, stay on top and save themselves.
C
chmod 755 "$R/DEBIAN"
dpkg-deb --build --root-owner-group "$R" "pkg/norang-memo_${V}_all.deb"

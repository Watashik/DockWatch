#!/bin/sh
# AppImage для любого дистрибутива (x86_64): свой Python 3.12 + PySide6 внутри, системные утилиты (pactl, nmcli, udisksctl…)
# берутся из системы. sh packaging/appimage/build-appimage.sh → ./DockWatch-x86_64.AppImage
set -e
cd "$(dirname "$0")/../.."
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' dockwatch.py)
W=$(mktemp -d)
# готовый переносимый Python от проекта python-appimage (manylinux2014 — работает на всех современных дистрибутивах)
URL=$(curl -fsSL https://api.github.com/repos/niess/python-appimage/releases/tags/python3.12 |
      grep -o '"browser_download_url": *"[^"]*cp312-cp312-manylinux2014_x86_64.AppImage"' | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')
curl -fsSL -o "$W/python.AppImage" "$URL"
chmod +x "$W/python.AppImage"
(cd "$W" && ./python.AppImage --appimage-extract >/dev/null)
R="$W/squashfs-root"
PYREL=$(cd "$R" && find opt usr -path '*bin/python3.1[0-9]' \( -type f -o -type l \) 2>/dev/null | sort | head -1)  # где лежит Python
[ -n "$PYREL" ] && PYREL=$(cd "$R" && realpath --relative-to=. "$(readlink -f "$PYREL")")  # ссылка → настоящий файл
echo "python inside AppImage: $PYREL"; ls -la "$R/opt" "$R/usr/bin" 2>&1 | head -20; [ -n "$PYREL" ] || { echo "::error::no python in the base AppImage"; ls -R "$R" | head -50; exit 1; }
"$R/$PYREL" -m pip install -q --no-warn-script-location PySide6-Essentials
mkdir -p "$R/opt/dockwatch"
cp -r dockwatch.py profiles data CHANGELOG.md LICENSE "$R/opt/dockwatch/"
rm -f "$R"/*.desktop "$R"/*.png "$R"/*.svg "$R"/.DirIcon
cp data/dockwatch.desktop "$R/dockwatch.desktop"
sed -i 's|^Exec=.*|Exec=dockwatch|' "$R/dockwatch.desktop"
cp data/dockwatch.svg "$R/dockwatch.svg"; cp data/dockwatch.svg "$R/.DirIcon"
cat > "$R/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/@PYREL@" -s "$HERE/opt/dockwatch/dockwatch.py" "$@"
RUN
sed -i "s|@PYREL@|$PYREL|" "$R/AppRun"
chmod +x "$R/AppRun"
rm -rf "$R"/usr/share/tcltk "$R"/opt/python3.12/lib/python3.12/tkinter "$R"/opt/python3.12/lib/python3.12/test  # не нужны — меньше файл
chmod -R a+rX "$R"  # распакованное лежит с правами 0700 — у других пользователей AppImage не запустился бы
curl -fsSL -o "$W/appimagetool" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x "$W/appimagetool"
ARCH=x86_64 "$W/appimagetool" --appimage-extract-and-run "$R" DockWatch-x86_64.AppImage >/dev/null 2>&1 || \
  ARCH=x86_64 "$W/appimagetool" "$R" DockWatch-x86_64.AppImage
rm -rf "$W"
ls -la DockWatch-x86_64.AppImage

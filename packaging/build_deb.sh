#!/usr/bin/env bash
# Construye dist/recortes_<versión>_amd64.deb (sin sudo).
#   MAINTAINER="Nombre <correo>" packaging/build_deb.sh
# Incluye PySide6 (LGPLv3) recortado a lo que usa la app; el resto sale de apt.
set -euo pipefail
export LC_ALL=C
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/recortes/__init__.py")"
MAINTAINER="${MAINTAINER:-Recortes <recortes@localhost.invalid>}"
PY="${PYTHON:-$ROOT/.venv/bin/python}"
STAGE="$ROOT/build/deb/recortes_${VERSION}_amd64"
LIB="$STAGE/opt/recortes/lib"
rm -rf "$STAGE" && mkdir -p "$LIB" "$STAGE/opt/recortes/app" "$STAGE/DEBIAN" "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" "$STAGE/usr/share/doc/recortes"

echo "==> Dependencias Python (PySide6-Essentials)"
"$PY" -m pip install -q --no-compile --target "$LIB" "PySide6-Essentials==$("$PY" -c 'import PySide6; print(PySide6.__version__)')"

echo "==> Recortando PySide6 a lo necesario"
P="$LIB/PySide6"
KEEP_MODULES="QtCore QtGui QtWidgets QtNetwork QtDBus QtSvg"
for so in "$P"/Qt*.abi3.so; do
  m="$(basename "$so" .abi3.so)"; [[ " $KEEP_MODULES " == *" $m "* ]] || rm -f "$so"
done
rm -rf "$P"/*.pyi "$P"/include "$P"/typesystems "$P"/glue "$P"/scripts "$P"/doc "$P"/support/deprecated.py \
  "$P"/assistant "$P"/designer "$P"/linguist "$P"/lrelease "$P"/lupdate "$P"/qml* "$P"/svgtoqml \
  "$P"/libpyside6qml* "$P"/Qt/qml "$P"/Qt/metatypes "$P"/Qt/libexec
find "$P/Qt/translations" -type f ! -name 'qtbase_*.qm' -delete
( cd "$P/Qt/plugins" && rm -rf designer egldeviceintegrations networkinformation printsupport qmltooling \
    sqldrivers tls vectorimageformats wayland-* generic )
( cd "$P/Qt/plugins/platforms" && find . -type f ! -name libqxcb.so ! -name libqoffscreen.so -delete )
rm -f "$P/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so"
KEEP_LIBS="Core Gui Widgets Network DBus XcbQpa OpenGL Svg"
for so in "$P"/Qt/lib/libQt6*; do
  name="$(basename "$so" | sed -E 's/^libQt6([A-Za-z]+)\.so.*/\1/')"
  [[ " $KEEP_LIBS " == *" $name "* ]] || rm -f "$so"
done
# Plugins que quedaron sin sus bibliotecas Qt
for so in $(find "$P/Qt/plugins" -name '*.so'); do
  if LD_LIBRARY_PATH="$P/Qt/lib" ldd "$so" | grep -q 'libQt6.*not found'; then rm -f "$so"; fi
done
find "$LIB" -name '__pycache__' -prune -exec rm -rf {} +

echo "==> Verificando bibliotecas y calculando dependencias de apt"
missing=$(find "$LIB" -name '*.so*' -type f -exec sh -c 'LD_LIBRARY_PATH="$1/PySide6/Qt/lib" ldd "$2" 2>/dev/null | grep "not found"' _ "$LIB" {} \; | sort -u || true)
if [[ -n "$missing" ]]; then
  if echo "$missing" | grep -qv libxcb-cursor; then echo "Faltan bibliotecas:"; echo "$missing"; exit 1; fi
fi
# Solo dependencias directas (NEEDED) que no estén incluidas en el paquete
bundled=$(find "$LIB" -name '*.so*' -type f -printf '%f\n' | sort -u)
needed=$(find "$LIB" -name '*.so*' -type f -exec readelf -d {} \; 2>/dev/null \
  | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p' | sort -u)
pkgs=$(for n in $needed; do
    case "$n" in libQt6*|libpyside6*|libshiboken6*|libicu*|libxcb-cursor*) continue;; esac
    grep -qx "$n" <<<"$bundled" && continue
    path=$(ldconfig -p | awk -v n="$n" '$1==n && /x86-64/ {print $NF; exit}')
    [[ -n "$path" ]] && { dpkg -S "$(readlink -f "$path")" 2>/dev/null || dpkg -S "$path" 2>/dev/null; }
  done | cut -d: -f1 | sort -u | { grep -vE "^(libc6|libgcc-s1|libstdc\+\+6)$" || true; } | tr '\n' ',' | sed 's/,$//; s/,/, /g')
DEPENDS="python3 (>= 3.9), python3-xlib, python3-jeepney, libxcb-cursor0, libc6, libstdc++6${pkgs:+, $pkgs}"

echo "==> Aplicación"
cp -a "$ROOT/recortes" "$STAGE/opt/recortes/app/"
find "$STAGE/opt/recortes/app" -name '__pycache__' -prune -exec rm -rf {} +
cat > "$STAGE/usr/bin/recortes" <<'EOS'
#!/bin/sh
PYTHONPATH="/opt/recortes/app:/opt/recortes/lib${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m recortes "$@"
EOS
chmod 755 "$STAGE/usr/bin/recortes"
cat > "$STAGE/usr/share/applications/recortes.desktop" <<'EOS'
[Desktop Entry]
Type=Application
Name=Recortes
Comment=Capturas de pantalla, anotaciones y recortes fijados
Exec=/usr/bin/recortes
Icon=accessories-screenshot
Categories=Utility;Graphics;
EOS
cat > "$STAGE/usr/share/doc/recortes/copyright" <<'EOS'
Recortes: capturas de pantalla al estilo Snipaste.

Componentes de terceros incluidos en /opt/recortes/lib:
  PySide6 / Shiboken6 / Qt 6 — The Qt Company Ltd. — LGPL-3.0 (ver archivos de licencia
  en /opt/recortes/lib/*.dist-info). Se distribuyen como bibliotecas dinámicas sin modificar;
  pueden reemplazarse por otra versión compatible.
EOS
find "$LIB" -maxdepth 2 -path '*dist-info*' -iname '*LICENSE*' -exec cp {} "$STAGE/usr/share/doc/recortes/" \; 2>/dev/null || true

INSTALLED_KB=$(du -sk "$STAGE" | cut -f1)
cat > "$STAGE/DEBIAN/control" <<EOS
Package: recortes
Version: $VERSION
Architecture: amd64
Maintainer: $MAINTAINER
Installed-Size: $INSTALLED_KB
Depends: $DEPENDS
Recommends: tesseract-ocr, tesseract-ocr-spa
Section: graphics
Priority: optional
Description: Capturas de pantalla al estilo Snipaste para Linux
 Captura de regiones y ventanas, anotaciones (formas, flechas, texto,
 numeración, pixelado y tapado), recortes fijados siempre visibles,
 historial y extracción de texto (OCR). Pensado para X11; Wayland experimental.
EOS
find "$STAGE" -type d -exec chmod 755 {} +
mkdir -p "$ROOT/dist"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$ROOT/dist/recortes_${VERSION}_amd64.deb" >/dev/null
echo "==> Listo: dist/recortes_${VERSION}_amd64.deb ($(du -h "$ROOT/dist/recortes_${VERSION}_amd64.deb" | cut -f1), instalado ~$((INSTALLED_KB / 1024)) MB)"
echo "    Depends: $DEPENDS"

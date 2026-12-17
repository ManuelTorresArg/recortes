#!/usr/bin/env bash
# Construye dist/recortes_<versión>_<arch>.deb (sin sudo).
#   MAINTAINER="Nombre <correo>" packaging/build_deb.sh
# Incluye PySide6 (LGPLv3) recortado a lo que usa la app; el resto sale de apt.
set -euo pipefail
shopt -s nullglob
umask 022
export LC_ALL=C.UTF-8

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${VERSION:-$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/recortes/__init__.py")}"
ARCH="${ARCH:-$(dpkg --print-architecture)}"
MAINTAINER="${MAINTAINER:-Recortes <recortes@localhost.invalid>}"
if [[ -n "${PYTHON:-}" ]]; then
  PY="$PYTHON"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="python3"
fi

STAGE="$ROOT/build/deb/recortes_${VERSION}_${ARCH}"
LIB="$STAGE/opt/recortes/lib"
DEB="$ROOT/dist/recortes_${VERSION}_${ARCH}.deb"

rm -rf "$STAGE"
mkdir -p \
  "$LIB" \
  "$STAGE/opt/recortes/app" \
  "$STAGE/DEBIAN" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps" \
  "$STAGE/usr/share/man/man1" \
  "$STAGE/usr/share/doc/recortes"

echo "==> Dependencias Python (PySide6-Essentials)"
SITE_PKGS="$("$PY" -c 'import PySide6, os; print(os.path.dirname(os.path.dirname(PySide6.__file__)))' 2>/dev/null || true)"
if [[ -n "$SITE_PKGS" && -d "$SITE_PKGS/PySide6" && -d "$SITE_PKGS/shiboken6" ]]; then
  echo "    Copiando desde entorno local ($SITE_PKGS)"
  cp -a "$SITE_PKGS/PySide6" "$SITE_PKGS/shiboken6" "$LIB/"
  for di in "$SITE_PKGS"/pyside6_essentials-*.dist-info "$SITE_PKGS"/shiboken6-*.dist-info; do
    cp -a "$di" "$LIB/"
  done
else
  echo "    Descargando PySide6-Essentials vía pip"
  "$PY" -m pip install -q --no-compile --target "$LIB" "PySide6-Essentials>=6.6"
fi
rm -rf "$LIB/bin"

echo "==> Recortando PySide6 y shiboken6 a lo necesario"
P="$LIB/PySide6"
KEEP_MODULES="QtCore QtGui QtWidgets QtNetwork QtDBus QtSvg"
for so in "$P"/Qt*.abi3.so; do
  m="$(basename "$so" .abi3.so)"
  [[ " $KEEP_MODULES " == *" $m "* ]] || rm -f "$so"
done
rm -rf \
  "$P"/*.pyi "$P"/include "$P"/typesystems "$P"/glue "$P"/scripts "$P"/doc "$P"/lib \
  "$P"/support/deprecated.py \
  "$P"/assistant "$P"/designer "$P"/linguist "$P"/lrelease "$P"/lupdate "$P"/qml* "$P"/svgtoqml \
  "$P"/libpyside6qml* "$P"/Qt/qml "$P"/Qt/metatypes "$P"/Qt/libexec \
  "$LIB/shiboken6/lib" "$LIB/shiboken6/include" "$LIB/shiboken6"/*.pyi
# libxcb-cursor0 se declara en Depends (no empaquetar copia local de install.sh)
rm -f "$P/Qt/lib"/libxcb-cursor*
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
while IFS= read -r -d '' so; do
  if LD_LIBRARY_PATH="$P/Qt/lib" ldd "$so" 2>/dev/null | grep -q 'libQt6.*not found'; then
    rm -f "$so"
  fi
done < <(find "$P/Qt/plugins" -name '*.so' -print0)
find "$LIB" -name '__pycache__' -prune -exec rm -rf {} +

echo "==> Verificando bibliotecas y calculando dependencias de apt"
missing=$(find "$LIB" -name '*.so*' -type f -exec sh -c 'LD_LIBRARY_PATH="$1/PySide6/Qt/lib" ldd "$2" 2>/dev/null | grep "not found"' _ "$LIB" {} \; | sort -u || true)
if [[ -n "$missing" ]]; then
  if echo "$missing" | grep -qv libxcb-cursor; then
    echo "Faltan bibliotecas:" >&2
    echo "$missing" >&2
    exit 1
  fi
fi

case "$ARCH" in
  amd64) LDCONFIG_TAG="x86-64" ;;
  arm64) LDCONFIG_TAG="AArch64" ;;
  *)     LDCONFIG_TAG="" ;;
esac

# Solo dependencias directas (NEEDED) que no estén incluidas en el paquete
bundled=$(find "$LIB" -name '*.so*' -type f -printf '%f\n' | sort -u)
needed=$(find "$LIB" -name '*.so*' -type f -exec readelf -d {} \; 2>/dev/null \
  | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p' | sort -u)
pkgs=$(for n in $needed; do
    case "$n" in libQt6*|libpyside6*|libshiboken6*|libicu*|libxcb-cursor*) continue;; esac
    grep -qx "$n" <<<"$bundled" && continue
    path=$(ldconfig -p | awk -v n="$n" -v tag="$LDCONFIG_TAG" '$1==n && (tag=="" || index($0, tag)) {print $NF; exit}')
    [[ -n "$path" ]] && { dpkg -S "$(readlink -f "$path")" 2>/dev/null || dpkg -S "$path" 2>/dev/null; }
  done | cut -d: -f1 | sort -u | { grep -vE "^(libc6|libgcc-s1|libstdc\+\+6)$" || true; } | tr '\n' ',' | sed 's/,$//; s/,/, /g')
DEPENDS="python3 (>= 3.9), python3-xlib, python3-jeepney, libxcb-cursor0, libc6, libstdc++6${pkgs:+, $pkgs}"

echo "==> Aplicación, ícono, lanzador y documentación"
cp -a "$ROOT/recortes" "$STAGE/opt/recortes/app/"
find "$STAGE/opt/recortes/app" -name '__pycache__' -prune -exec rm -rf {} +

cat > "$STAGE/usr/bin/recortes" <<'EOS'
#!/bin/sh
PYTHONPATH="/opt/recortes/app:/opt/recortes/lib${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m recortes "$@"
EOS
chmod 755 "$STAGE/usr/bin/recortes"

cp "$ROOT/packaging/recortes.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/recortes.svg"

cat > "$STAGE/usr/share/applications/recortes.desktop" <<'EOS'
[Desktop Entry]
Version=1.0
Type=Application
Name=Recortes
GenericName=Captura de pantalla
Comment=Capturas de pantalla, anotaciones y recortes fijados
Exec=/usr/bin/recortes
Icon=recortes
Terminal=false
StartupNotify=false
StartupWMClass=recortes
Categories=Graphics;2DGraphics;
Keywords=screenshot;captura;recorte;snipaste;anotaciones;ocr;
Actions=capture;pin;settings;

[Desktop Action capture]
Name=Capturar pantalla
Exec=/usr/bin/recortes capture

[Desktop Action pin]
Name=Fijar portapapeles
Exec=/usr/bin/recortes pin

[Desktop Action settings]
Name=Configuración
Exec=/usr/bin/recortes settings
EOS

gzip -9nc "$ROOT/packaging/recortes.1" > "$STAGE/usr/share/man/man1/recortes.1.gz"

cat > "$STAGE/usr/share/doc/recortes/copyright" <<EOS
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: recortes

Files: /opt/recortes/app/* /usr/bin/recortes /usr/share/*
Copyright: 2026 $MAINTAINER
License: custom
 Recortes: capturas de pantalla al estilo Snipaste para Linux.

Files: /opt/recortes/lib/PySide6/* /opt/recortes/lib/shiboken6/*
Copyright: The Qt Company Ltd.
License: LGPL-3.0-only
 PySide6, Shiboken6 y Qt 6 se distribuyen bajo LGPL-3.0 como bibliotecas
 dinámicas sin modificar y pueden reemplazarse por otra versión compatible.
 En sistemas Debian, el texto completo de la licencia LGPL-3 se encuentra en
 /usr/share/common-licenses/LGPL-3 (ver también /opt/recortes/lib/*.dist-info/METADATA).
EOS

BUILD_DATE="$(date -R)"
gzip -9n > "$STAGE/usr/share/doc/recortes/changelog.Debian.gz" <<EOS
recortes ($VERSION) unstable; urgency=medium

  * Empaquetado de Recortes $VERSION para Debian/Ubuntu/Linux Mint.

 -- $MAINTAINER  $BUILD_DATE
EOS

echo "==> Validando lanzador y entorno empaquetado"
if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$STAGE/usr/share/applications/recortes.desktop"
fi

if /usr/bin/python3 -c 'import Xlib, jeepney' 2>/dev/null; then
  PYTHONDONTWRITEBYTECODE=1 \
  QT_QPA_PLATFORM=offscreen \
  PYTHONPATH="$STAGE/opt/recortes/app:$STAGE/opt/recortes/lib" \
  /usr/bin/python3 - <<'PY'
import sys
from PySide6.QtWidgets import QApplication
import recortes, recortes.app, recortes.capture, recortes.pin, recortes.ocr, recortes.settings_dialog, recortes.wayland, recortes.x11windows
app = QApplication(sys.argv[:1])
assert recortes.__version__
app.quit()
PY
  echo "    Smoke test con /usr/bin/python3: OK"
else
  echo "    (Omitiendo smoke test completo: faltan python3-xlib o python3-jeepney en el sistema)"
fi

echo "==> Scripts de mantenimiento y metadatos DEBIAN"
cat > "$STAGE/DEBIAN/postinst" <<'EOS'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  /usr/bin/python3 -m compileall -q /opt/recortes/app >/dev/null 2>&1 || true
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  fi
  echo "Recortes instalado. Iniciá con 'recortes' o desde el menú de aplicaciones."
  echo "En Configuración (bandeja o 'recortes settings') podés activar atajos y autoarranque."
fi
EOS

cat > "$STAGE/DEBIAN/prerm" <<'EOS'
#!/bin/sh
set -e
case "$1" in
  remove|upgrade|deconfigure)
    find /opt/recortes/app /opt/recortes/lib -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
    ;;
esac
EOS

cat > "$STAGE/DEBIAN/postrm" <<'EOS'
#!/bin/sh
set -e
case "$1" in
  remove|purge)
    if command -v update-desktop-database >/dev/null 2>&1; then
      update-desktop-database -q /usr/share/applications || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
      gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
    fi
    ;;
esac
EOS

# Normalizar permisos antes de calcular Installed-Size y md5sums
find "$STAGE" -type d -exec chmod 755 {} +
find "$STAGE" -type f -exec chmod go-w {} +
find "$STAGE/opt/recortes/app" "$STAGE/usr/share" -type f -exec chmod 644 {} +
chmod 755 "$STAGE/usr/bin/recortes" "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/prerm" "$STAGE/DEBIAN/postrm"

INSTALLED_KB=$(du -sk --exclude="$STAGE/DEBIAN" "$STAGE" | cut -f1)
cat > "$STAGE/DEBIAN/control" <<EOS
Package: recortes
Version: $VERSION
Architecture: $ARCH
Maintainer: $MAINTAINER
Installed-Size: $INSTALLED_KB
Depends: $DEPENDS
Recommends: tesseract-ocr, tesseract-ocr-spa
Suggests: tesseract-ocr-eng
Section: graphics
Priority: optional
Description: Capturas de pantalla al estilo Snipaste para Linux
 Captura de regiones y ventanas, anotaciones (formas, flechas, texto,
 numeración, pixelado y tapado), recortes fijados siempre visibles,
 historial y extracción de texto (OCR). Pensado para X11; Wayland experimental.
EOS
chmod 644 "$STAGE/DEBIAN/control"

(
  cd "$STAGE"
  find . -type f ! -path './DEBIAN/*' -printf '%P\0' | sort -z | xargs -0 md5sum > "$STAGE/DEBIAN/md5sums"
)
chmod 644 "$STAGE/DEBIAN/md5sums"

mkdir -p "$ROOT/dist"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$DEB" >/dev/null
(
  cd "$ROOT/dist"
  sha256sum "$(basename "$DEB")" > "$(basename "$DEB").sha256"
)

echo "==> Listo: dist/$(basename "$DEB") ($(du -h "$DEB" | cut -f1), instalado ~$((INSTALLED_KB / 1024)) MB)"
echo "    SHA256:  dist/$(basename "$DEB").sha256"
echo "    Depends: $DEPENDS"

#!/usr/bin/env bash
# Instala Recortes para el usuario actual (sin sudo).
#   ./install.sh               instala (atajos F1 = capturar, F3 = fijar portapapeles)
#   CAPTURE_KEY='<Primary><Shift>a' ./install.sh   otra tecla
#   ./install.sh --uninstall   desinstala (no borra el código ni el venv)
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin/recortes"
DESKTOP="$HOME/.local/share/applications/recortes.desktop"
AUTOSTART="$HOME/.config/autostart/recortes.desktop"
CAPTURE_KEY="${CAPTURE_KEY:-F1}"
PIN_KEY="${PIN_KEY:-F3}"
has_cinnamon() { gsettings list-schemas 2>/dev/null | grep -qx org.cinnamon.desktop.keybindings; }

if [[ "${1:-}" == "--uninstall" ]]; then
  "$BIN" quit 2>/dev/null || true
  has_cinnamon && PYTHONPATH="$DIR" python3 -m recortes.keybindings remove
  rm -f "$BIN" "$DESKTOP" "$AUTOSTART"
  echo "Recortes desinstalado."
  exit 0
fi

# 1) Entorno virtual y dependencias
if [[ ! -x "$DIR/.venv/bin/python" ]]; then
  python3 -m venv "$DIR/.venv" 2>/dev/null || python3 -m venv --without-pip "$DIR/.venv"
fi
if ! "$DIR/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
  tmp="$(mktemp -d)"; curl -sSfL https://bootstrap.pypa.io/get-pip.py -o "$tmp/get-pip.py"
  "$DIR/.venv/bin/python" -I "$tmp/get-pip.py" -q; rm -rf "$tmp"
fi
"$DIR/.venv/bin/python" -m pip install -q -r "$DIR/requirements.txt"

# 2) Qt >= 6.5 necesita libxcb-cursor0 en X11
if ! ldconfig -p | grep -q libxcb-cursor.so.0; then
  QTLIB="$("$DIR/.venv/bin/python" -c 'import PySide6, os; print(os.path.join(os.path.dirname(PySide6.__file__), "Qt", "lib"))')"
  if [[ ! -e "$QTLIB/libxcb-cursor.so.0" ]]; then
    echo "Falta libxcb-cursor0; la descargo localmente (recomendado: sudo apt install libxcb-cursor0)."
    tmp="$(mktemp -d)"; (cd "$tmp" && apt download libxcb-cursor0 >/dev/null)
    [[ -f "$tmp/libxcb-cursor0.tar.gz" ]] && tar xzf "$tmp/libxcb-cursor0.tar.gz" -C "$tmp"
    dpkg-deb -x "$(find "$tmp" -name 'libxcb-cursor0_*.deb' | head -1)" "$tmp/x"
    cp -a "$tmp"/x/usr/lib/*/libxcb-cursor.so.0* "$QTLIB/"; rm -rf "$tmp"
  fi
fi

# 3) Lanzador, menú y autoarranque
mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$(dirname "$AUTOSTART")"
cat > "$BIN" <<EOS
#!/usr/bin/env bash
PYTHONPATH="$DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec "$DIR/.venv/bin/python" -m recortes "\$@"
EOS
chmod +x "$BIN"
cat > "$DESKTOP" <<EOS
[Desktop Entry]
Type=Application
Name=Recortes
Comment=Capturas de pantalla, anotaciones y recortes fijados
Exec=$BIN
Icon=accessories-screenshot
Categories=Utility;Graphics;
EOS
sed -e 's/^Name=Recortes$/Name=Recortes (autoarranque)/' "$DESKTOP" > "$AUTOSTART"
echo "X-GNOME-Autostart-enabled=true" >> "$AUTOSTART"

# 4) Atajos globales
if has_cinnamon; then
  echo "Atajos de Cinnamon:"
  PYTHONPATH="$DIR" python3 -m recortes.keybindings install "$BIN" "$CAPTURE_KEY" "$PIN_KEY"
else
  echo "No es Cinnamon: asigná manualmente '$BIN capture' y '$BIN pin' a atajos de tu escritorio."
fi

# 5) Iniciar
"$BIN" >/dev/null 2>&1 & disown
echo "Listo. Recortes quedó en la bandeja del sistema."

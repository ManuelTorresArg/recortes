# Recortes

Capturas de pantalla al estilo Snipaste para Linux. Python 3 + PySide6 (Qt 6, LGPL).
Probado en Linux Mint 22 / Cinnamon / X11. Wayland: experimental, sin probar en sesión real.

## Instalación

**Paquete (recomendado para distribuir):**
```bash
packaging/build_deb.sh                       # genera dist/recortes_<versión>_<arch>.deb (+ .sha256)
sudo apt install ./dist/recortes_*_amd64.deb
sudo apt install tesseract-ocr tesseract-ocr-spa   # opcional, para OCR
```
Luego, en *Configuración…* (bandeja), activar atajos y autoarranque.

**Desde el código (sin sudo):**
```bash
./install.sh                 # venv, lanzador, autoarranque y atajos F1/F3 (Cinnamon)
CAPTURE_KEY='Ctrl+Shift+A' PIN_KEY='Ctrl+Shift+P' ./install.sh
./install.sh --uninstall
```

## Uso

| Acción | Cómo |
|---|---|
| Capturar | `F1`, clic en la bandeja o `recortes capture` |
| Fijar el portapapeles (imagen o texto) | `F3` o `recortes pin` |
| Historial de recortes | Bandeja → Historial (clic = fijar) |
| Configuración | Bandeja → Configuración… o `recortes settings` |
| Cerrar fijados / salir | `recortes close-pins` / `recortes quit` |

**Durante la captura**

- Pasar el mouse resalta ventana o monitor; clic lo selecciona; arrastrar dibuja un área.
- Asas para redimensionar; arrastrar adentro mueve; flechas mueven 1 px (Shift: 10 px).
- `,` / `.` recuperan regiones de recortes anteriores.
- Lupa con coordenadas y color; `C` (sin selección) copia el color en HEX.
- Herramientas: rectángulo `R`, elipse `E`, flecha `A`, lápiz `P`, resaltador `M`, texto `T`,
  numeración `N`, pixelar `X`, tapar `B`; 6 colores, 3 grosores.
- **Editar anotaciones:** clic sobre una forma la selecciona; arrastrar la mueve; `Supr` la borra;
  cambiar color/grosor la modifica; flechas la desplazan. Doble clic sobre un texto lo edita.
- Texto: `Enter` confirma, `Shift+Enter` nueva línea, `Esc` cancela.
- **Datos sensibles:** usar *tapar* (`B`). El pixelado puede revertirse parcialmente en texto.
- `Enter` / `Ctrl+C` / doble clic: copiar · `Ctrl+S`: guardar · `F3`: fijar · `Aa`: OCR
- `Ctrl+Z` deshacer · `Ctrl+Y` rehacer · clic derecho: descartar selección · `Esc`: salir.

**Recorte fijado**

- Arrastrar mueve, rueda zoom, `Ctrl`+rueda opacidad, `Espacio` anotar, doble clic/`Esc` cerrar.
- Menú contextual: copiar, guardar, anotar, extraer texto (OCR), zoom, opacidad.

## Privacidad y errores

- Historial en `~/.local/share/recortes/history` (permisos 0700). Se desactiva o vacía desde la bandeja/configuración.
- El OCR usa la imagen anotada: lo tapado no se extrae. Corre localmente (Tesseract).
- Errores: no cierran la app; se registran en `~/.local/state/recortes/recortes.log`.

## Wayland (experimental)

La app corre sobre XWayland y pide la imagen al portal de escritorio. Sin autodetección de
ventanas. No probado en una sesión Wayland real.

## Pruebas

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```
Simulan mouse y teclado sobre capturas sintéticas; no tocan la pantalla ni la configuración real.

## Estructura

```
recortes/
  app.py             proceso residente: bandeja, instancia única, coordinación
  capture.py         overlay de captura/edición, lupa, barra de herramientas
  shapes.py          anotaciones
  pin.py             ventana fijada
  history.py         historial de recortes
  ocr.py             extracción de texto (tesseract)
  config.py          configuración y autoarranque
  settings_dialog.py diálogo de configuración
  keybindings.py     atajos globales de Cinnamon
  wayland.py         captura vía portal (experimental)
  x11windows.py      detección de ventanas
packaging/
  build_deb.sh       generador de paquete .deb (incluye postinst/prerm/postrm y validación)
  recortes.svg       ícono vectorial
  recortes.1         página de manual
```

## Licencias

PySide6/Qt se distribuyen bajo LGPL-3.0 como bibliotecas dinámicas sin modificar
(ver `/usr/share/doc/recortes/` en el paquete).

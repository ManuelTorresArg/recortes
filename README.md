# Recortes

Capturas de pantalla al estilo Snipaste para Linux (X11). Python 3 + PySide6 (Qt 6, LGPL).

## Instalación

```bash
./install.sh                 # venv + dependencias, lanzador, autoarranque y atajos F1/F3 (Cinnamon)
CAPTURE_KEY='<Primary><Shift>a' PIN_KEY='<Primary><Shift>p' ./install.sh   # otras teclas
./install.sh --uninstall
```

Recomendado (requisito de Qt ≥ 6.5 en X11): `sudo apt install libxcb-cursor0`.
Si no está instalado, el instalador lo descarga y lo deja dentro del venv.

## Uso

| Acción | Cómo |
|---|---|
| Capturar | `F1`, clic en el ícono de la bandeja, o `recortes capture` |
| Fijar el portapapeles (imagen o texto) | `F3` o `recortes pin` |
| Cerrar todos los fijados / salir | `recortes close-pins` / `recortes quit` |

**Durante la captura**

- Pasar el mouse resalta la ventana o el monitor; un clic lo selecciona. Arrastrar dibuja un área.
- Asas para redimensionar; arrastrar adentro mueve; flechas mueven 1 px (Shift: 10 px).
- Lupa con coordenadas y color; `C` (sin selección) copia el color en HEX.
- Herramientas: rectángulo `R`, elipse `E`, flecha `A`, lápiz `P`, resaltador `M`, texto `T`, pixelar `X`, tapar `B`; 6 colores y 3 grosores.
- **Datos sensibles:** usar *tapar* (`B`, negro sólido). El pixelado no es seguro para texto: puede revertirse parcialmente.
- `Enter` / `Ctrl+C` / doble clic: copiar · `Ctrl+S`: guardar · `F3` / `Ctrl+T`: fijar · `Ctrl+Z`: deshacer
- Clic derecho: descartar la selección (o salir si no hay) · `Esc`: salir.

**Recorte fijado**

- Arrastrar para mover, rueda para zoom, `Ctrl`+rueda para opacidad, flechas para mover.
- `Ctrl+C` copiar, `Ctrl+S` guardar, `Ctrl+0` zoom 100 %, doble clic o `Esc` cerrar; menú con clic derecho.

## Errores

Los errores no cierran la app: se registran en `~/.local/state/recortes/recortes.log` y se avisa en la bandeja.

## Pruebas

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

Simulan mouse y teclado sobre una captura sintética; no tocan la pantalla real.

## Estructura

```
recortes/
  app.py         proceso residente: bandeja, instancia única (QLocalServer), comandos
  capture.py     overlay de captura, lupa, barra de herramientas
  shapes.py      anotaciones (rect, elipse, flecha, lápiz, resaltador, texto, mosaico)
  pin.py         ventana fijada
  x11windows.py  detección de ventanas vía python-xlib
  utils.py       guardar, portapapeles, íconos
scripts/keybindings.py   atajos globales de Cinnamon (gsettings)
```

## Limitaciones conocidas

- Solo X11. En Wayland la captura y las ventanas "siempre arriba" requieren el portal de escritorio y no están implementadas.
- Los atajos globales se registran en Cinnamon; en otros escritorios hay que asignarlos a mano.

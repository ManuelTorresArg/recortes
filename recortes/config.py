"""Configuración persistente (QSettings, ~/.config/recortes/recortes.conf)."""
from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

DEFAULTS: dict[str, object] = {
    "save_dir": "",            # vacío = ~/Imágenes/Recortes
    "format": "png",           # png | jpg | webp
    "history_enabled": True,
    "history_max": 30,
    "ocr_langs": "spa+eng",
    "capture_key": "F1",       # formato de QKeySequence
    "pin_key": "F3",
    "last_dir": "",
}

FORMATS = ("png", "jpg", "webp")


class Config:
    def __init__(self, settings: QSettings | None = None):
        self.s = settings or QSettings("recortes", "recortes")

    def get(self, key: str):
        default = DEFAULTS[key]
        return self.s.value(key, default, type=type(default))

    def set(self, key: str, value) -> None:
        self.s.setValue(key, value)
        self.s.sync()

    def save_dir(self) -> Path:
        for candidate in (self.get("last_dir"), self.get("save_dir")):
            if candidate and Path(candidate).is_dir():
                return Path(candidate)
        pics = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        d = Path(pics or Path.home()) / "Recortes"
        d.mkdir(parents=True, exist_ok=True)
        return d


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "recortes"


def launcher_command() -> str:
    """Comando para invocar la app desde atajos o autoarranque."""
    found = shutil.which("recortes")
    if found:
        return found
    pkg_root = str(Path(__file__).resolve().parents[1])
    return f"env PYTHONPATH={shlex.quote(pkg_root)} {shlex.quote(sys.executable)} -m recortes"


AUTOSTART_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "recortes.desktop"


def autostart_enabled() -> bool:
    return AUTOSTART_FILE.exists()


def set_autostart(enabled: bool) -> None:
    if not enabled:
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART_FILE.write_text(
        "[Desktop Entry]\nType=Application\nName=Recortes\n"
        "Comment=Capturas de pantalla, anotaciones y recortes fijados\n"
        f"Exec={launcher_command()}\nIcon=accessories-screenshot\n"
        "X-GNOME-Autostart-enabled=true\n", encoding="utf-8")

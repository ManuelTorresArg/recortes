"""Historial de recortes (imágenes ya anotadas + región de pantalla de origen).

Se guarda en ~/.local/share/recortes/history con permisos 0700: las capturas pueden
contener datos sensibles. Se puede desactivar o vaciar desde la configuración/bandeja.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QPixmap

from .config import Config, data_dir


class History:
    def __init__(self, config: Config, directory: Path | None = None):
        self.config = config
        self.dir = directory or data_dir() / "history"
        self.index = self.dir / "index.json"

    @property
    def enabled(self) -> bool:
        return bool(self.config.get("history_enabled"))

    def _ensure_dir(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
            return [e for e in data if (self.dir / e["file"]).exists()]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _store(self, entries: list[dict]) -> None:
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.index)

    def add(self, pixmap: QPixmap, rect: QRect) -> None:
        if not self.enabled:
            return
        self._ensure_dir()
        name = f"{time.time_ns()}.png"
        path = self.dir / name
        if not pixmap.toImage().save(str(path), "PNG"):
            return
        os.chmod(path, 0o600)
        entries = self._load()
        entries.append({"file": name, "x": rect.x(), "y": rect.y(), "w": rect.width(), "h": rect.height(),
                        "time": time.time()})
        limit = max(1, int(self.config.get("history_max")))
        for old in entries[:-limit]:
            (self.dir / old["file"]).unlink(missing_ok=True)
        self._store(entries[-limit:])

    def entries(self) -> list[dict]:
        """Más reciente primero. Cada entrada tiene 'path' y 'rect' (globales)."""
        out = []
        for e in reversed(self._load()):
            out.append({"path": str(self.dir / e["file"]), "rect": QRect(e["x"], e["y"], e["w"], e["h"]),
                        "time": e.get("time", 0)})
        return out

    def rects(self) -> list[QRect]:
        return [e["rect"] for e in self.entries()]

    def clear(self) -> None:
        for e in self._load():
            (self.dir / e["file"]).unlink(missing_ok=True)
        self.index.unlink(missing_ok=True)

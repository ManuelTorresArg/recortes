"""Extracción de texto con Tesseract (proceso externo, asíncrono)."""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
import tempfile

from PySide6.QtCore import QObject, QProcess, Qt, Signal
from PySide6.QtGui import QPixmap

INSTALL_HINT = "sudo apt install tesseract-ocr tesseract-ocr-spa"


def tesseract_path() -> str | None:
    return shutil.which("tesseract")


@functools.lru_cache(maxsize=1)
def available_langs() -> tuple[str, ...]:
    exe = tesseract_path()
    if not exe:
        return ()
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(line.strip() for line in out.splitlines()[1:] if line.strip() and line.strip() != "osd")


def resolve_langs(requested: str) -> str | None:
    avail = available_langs()
    if not avail:
        return None
    chosen = [lang for lang in requested.replace(",", "+").split("+") if lang.strip() in avail]
    return "+".join(chosen) if chosen else ("eng" if "eng" in avail else avail[0])


def clean_text(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\f", "").splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "\n".join(lines)


class OcrJob(QObject):
    """Corre tesseract sobre un pixmap. Emite finished(texto) o failed(mensaje)."""

    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, pixmap: QPixmap, langs: str, parent=None):
        super().__init__(parent)
        self.pixmap = pixmap
        self.langs = langs
        self.proc: QProcess | None = None
        self.tmp: str | None = None

    def start(self) -> None:
        exe = tesseract_path()
        if not exe:
            self.failed.emit(f"Tesseract no está instalado. Instalalo con: {INSTALL_HINT}")
            return
        langs = resolve_langs(self.langs)
        if not langs:
            self.failed.emit(f"Tesseract no tiene idiomas instalados. Instalá: {INSTALL_HINT}")
            return
        img = self.pixmap.toImage()
        if img.width() < 1200:  # las capturas de pantalla son de baja resolución para OCR
            img = img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        fd, self.tmp = tempfile.mkstemp(prefix="recortes-ocr-", suffix=".png")  # 0600
        os.close(fd)
        img.save(self.tmp, "PNG")
        self.proc = QProcess(self)
        self.proc.finished.connect(self._done)
        self.proc.errorOccurred.connect(self._error)
        self.proc.start(exe, [self.tmp, "stdout", "-l", langs, "--psm", "3"])

    def _cleanup(self) -> None:
        if self.tmp:
            try:
                os.unlink(self.tmp)
            except OSError:
                pass
            self.tmp = None

    def _done(self, code, _status) -> None:
        self._cleanup()
        if code != 0:
            err = self.proc.readAllStandardError().data().decode(errors="ignore").strip()
            self.failed.emit(f"Tesseract falló: {err[:300]}")
            return
        self.finished.emit(clean_text(self.proc.readAllStandardOutput().data().decode(errors="ignore")))

    def _error(self, _err) -> None:
        if self.proc and self.proc.state() == QProcess.ProcessState.NotRunning and self.tmp:
            self._cleanup()
            self.failed.emit(f"No se pudo ejecutar tesseract: {self.proc.errorString()}")

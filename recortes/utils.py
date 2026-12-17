"""Utilidades compartidas: guardado, portapapeles e íconos."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog

from .config import Config

ACCENT = QColor("#1e90ff")


FILTERS = {"png": "PNG (*.png)", "jpg": "JPEG (*.jpg *.jpeg)", "webp": "WebP (*.webp)"}


def save_pixmap(pixmap: QPixmap, parent=None, config: Config | None = None) -> str | None:
    config = config or Config()
    fmt = config.get("format") if config.get("format") in FILTERS else "png"
    name = datetime.now().strftime(f"Recorte_%Y-%m-%d_%H-%M-%S.{fmt}")
    filters = [FILTERS[fmt]] + [v for k, v in FILTERS.items() if k != fmt] + ["BMP (*.bmp)"]
    path, _ = QFileDialog.getSaveFileName(parent, "Guardar recorte", str(config.save_dir() / name),
                                          ";;".join(filters))
    if not path:
        return None
    if not Path(path).suffix:
        path += f".{fmt}"
    img = pixmap.toImage()
    quality = 92 if Path(path).suffix.lower() in (".jpg", ".jpeg", ".webp") else -1
    if not img.save(path, None, quality):
        return None
    config.set("last_dir", str(Path(path).parent))
    return path


def copy_pixmap(pixmap: QPixmap) -> None:
    QApplication.clipboard().setImage(pixmap.toImage())


def text_to_pixmap(text: str, max_width: int = 640) -> QPixmap:
    font = QFont()
    font.setPixelSize(14)
    fm = QFontMetrics(font)
    flags = Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextExpandTabs
    br = fm.boundingRect(QRect(0, 0, max_width, 100000), int(flags), text)
    pad = 12
    pm = QPixmap(br.width() + 2 * pad, br.height() + 2 * pad)
    pm.fill(QColor("#fffdf2"))
    p = QPainter(pm)
    p.setFont(font)
    p.setPen(QColor("#222"))
    p.drawText(QRect(pad, pad, br.width(), br.height()), int(flags), text)
    p.end()
    return pm


def app_icon() -> QIcon:
    for name in ("recortes", "accessories-screenshot"):
        themed = QIcon.fromTheme(name)
        if not themed.isNull():
            return themed
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(ACCENT)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 12, 12)
    pen = QPen(QColor("white"), 6)
    pen.setCapStyle(Qt.PenCapStyle.SquareCap)
    p.setPen(pen)
    for x1, y1, x2, y2, x3, y3 in ((14, 26, 14, 14, 26, 14), (38, 14, 50, 14, 50, 26),
                                    (50, 38, 50, 50, 38, 50), (26, 50, 14, 50, 14, 38)):
        p.drawPolyline([QPoint(x1, y1), QPoint(x2, y2), QPoint(x3, y3)])
    p.end()
    return QIcon(pm)

"""Utilidades compartidas: guardado, portapapeles e íconos."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, QSettings, QStandardPaths, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog

ACCENT = QColor("#1e90ff")


def settings() -> QSettings:
    return QSettings("recortes", "recortes")


def default_save_dir() -> Path:
    last = settings().value("last_dir", "", type=str)
    if last and Path(last).is_dir():
        return Path(last)
    pics = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    d = Path(pics or Path.home()) / "Recortes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_pixmap(pixmap: QPixmap, parent=None) -> str | None:
    name = datetime.now().strftime("Recorte_%Y-%m-%d_%H-%M-%S.png")
    path, _ = QFileDialog.getSaveFileName(
        parent, "Guardar recorte", str(default_save_dir() / name),
        "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp);;BMP (*.bmp)")
    if not path:
        return None
    if not Path(path).suffix:
        path += ".png"
    img = pixmap.toImage()
    quality = 92 if Path(path).suffix.lower() in (".jpg", ".jpeg", ".webp") else -1
    if not img.save(path, None, quality):
        return None
    settings().setValue("last_dir", str(Path(path).parent))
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
    themed = QIcon.fromTheme("accessories-screenshot")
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

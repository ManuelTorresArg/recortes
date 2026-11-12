"""Ventana fijada (imagen flotante siempre visible)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QAction, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from .config import Config
from .utils import ACCENT, copy_pixmap, save_pixmap


class PinWindow(QWidget):
    closed = Signal(object)
    closeAllRequested = Signal()
    annotateRequested = Signal(object)   # self
    ocrRequested = Signal(QPixmap)

    MIN_SCALE, MAX_SCALE = 0.1, 8.0

    def __init__(self, pixmap: QPixmap, pos: QPoint, config: Config | None = None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Recorte fijado")
        self.config = config
        self.pixmap = pixmap
        self.base_size = pixmap.deviceIndependentSize().toSize()
        self.scale = 1.0
        self._drag_offset: QPoint | None = None
        self.resize(self.base_size)
        self.move(pos)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def set_pixmap(self, pixmap: QPixmap):
        """Reemplaza la imagen (p. ej. tras anotarla) y vuelve a zoom 100%."""
        self.pixmap = pixmap
        self.base_size = pixmap.deviceIndependentSize().toSize()
        self.scale = 1.0
        self.resize(self.base_size)
        self.update()

    # --- dibujo -----------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.scale < 1.0)
        p.drawPixmap(self.rect(), self.pixmap)
        color = ACCENT if self.isActiveWindow() else QColor(120, 120, 120, 200)
        p.setPen(QPen(color, 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if self.scale != 1.0 and self.underMouse():
            label = f"{round(self.scale * 100)}%"
            r = QRect(4, 4, p.fontMetrics().horizontalAdvance(label) + 10, 18)
            p.fillRect(r, QColor(0, 0, 0, 160))
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)

    def changeEvent(self, e):
        self.update()
        super().changeEvent(e)

    # --- mouse ------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None:
            self.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _):
        self._drag_offset = None

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.close()

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120
        if not steps:
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.setWindowOpacity(min(1.0, max(0.15, self.windowOpacity() + 0.1 * steps)))
        else:
            self.set_scale(self.scale * (1.1 ** steps), e.position())

    def set_scale(self, scale: float, anchor: QPointF | None = None):
        scale = min(self.MAX_SCALE, max(self.MIN_SCALE, scale))
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        rel_x, rel_y = anchor.x() / max(1, self.width()), anchor.y() / max(1, self.height())
        global_anchor = self.mapToGlobal(anchor.toPoint())
        self.scale = scale
        w = max(8, round(self.base_size.width() * scale))
        h = max(8, round(self.base_size.height() * scale))
        self.setGeometry(round(global_anchor.x() - rel_x * w), round(global_anchor.y() - rel_y * h), w, h)
        self.update()

    # --- teclado y menú ---------------------------------------------------
    def keyPressEvent(self, e):
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.close()
        elif ctrl and k == Qt.Key.Key_C:
            copy_pixmap(self.pixmap)
        elif ctrl and k == Qt.Key.Key_S:
            self.save()
        elif k == Qt.Key.Key_Space:
            self.annotateRequested.emit(self)
        elif ctrl and k == Qt.Key.Key_0:
            self.set_scale(1.0)
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.set_scale(self.scale * 1.1)
        elif k == Qt.Key.Key_Minus:
            self.set_scale(self.scale / 1.1)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            dx = {Qt.Key.Key_Left: -step, Qt.Key.Key_Right: step}.get(k, 0)
            dy = {Qt.Key.Key_Up: -step, Qt.Key.Key_Down: step}.get(k, 0)
            self.move(self.pos() + QPoint(dx, dy))
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction("Copiar\tCtrl+C", lambda: copy_pixmap(self.pixmap))
        m.addAction("Guardar como…\tCtrl+S", self.save)
        m.addAction("Anotar…\tEspacio", lambda: self.annotateRequested.emit(self))
        m.addAction("Extraer texto (OCR)", lambda: self.ocrRequested.emit(self.pixmap))
        m.addSeparator()
        m.addAction("Zoom 100%\tCtrl+0", lambda: self.set_scale(1.0))
        op = m.addMenu("Opacidad")
        for v in (100, 80, 60, 40):
            a = QAction(f"{v}%", op, checkable=True)
            a.setChecked(round(self.windowOpacity() * 100) == v)
            a.triggered.connect(lambda _=False, v=v: self.setWindowOpacity(v / 100))
            op.addAction(a)
        m.addSeparator()
        m.addAction("Cerrar\tEsc", self.close)
        m.addAction("Cerrar todos los fijados", self.closeAllRequested.emit)
        m.exec(e.globalPos())

    def save(self):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
        self.show()
        try:
            save_pixmap(self.pixmap, self, self.config)
        finally:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            self.show()

    def closeEvent(self, e):
        self.closed.emit(self)
        super().closeEvent(e)

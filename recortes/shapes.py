"""Anotaciones que se dibujan sobre el recorte."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


class Shape:
    def __init__(self, color: QColor, width: int):
        self.color = QColor(color)
        self.width = width

    def update(self, pos: QPointF) -> None:  # punto de arrastre actual
        pass

    def draw(self, p: QPainter) -> None:
        raise NotImplementedError

    def _pen(self, width: float | None = None) -> QPen:
        pen = QPen(self.color, width or self.width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen


class _TwoPoint(Shape):
    def __init__(self, start: QPointF, color, width):
        super().__init__(color, width)
        self.p1 = QPointF(start)
        self.p2 = QPointF(start)

    def update(self, pos):
        self.p2 = QPointF(pos)

    @property
    def rect(self) -> QRectF:
        return QRectF(self.p1, self.p2).normalized()


class RectShape(_TwoPoint):
    def draw(self, p):
        pen = self._pen()
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.rect)


class EllipseShape(_TwoPoint):
    def draw(self, p):
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(self.rect)


class ArrowShape(_TwoPoint):
    def draw(self, p):
        dx, dy = self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y()
        length = math.hypot(dx, dy)
        if length < 2:
            return
        head_len = min(max(12.0, self.width * 4.0), length)
        head_w = head_len * 0.65
        ux, uy = dx / length, dy / length
        base = QPointF(self.p2.x() - ux * head_len, self.p2.y() - uy * head_len)
        left = QPointF(base.x() - uy * head_w / 2, base.y() + ux * head_w / 2)
        right = QPointF(base.x() + uy * head_w / 2, base.y() - ux * head_w / 2)
        p.setPen(self._pen())
        p.drawLine(self.p1, base)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawPolygon(QPolygonF([self.p2, left, right]))


class PenShape(Shape):
    """Trazo a mano alzada. Con marker=True funciona como resaltador."""

    def __init__(self, start: QPointF, color, width, marker: bool = False):
        super().__init__(color, width)
        self.marker = marker
        self.points = [QPointF(start)]

    def update(self, pos):
        self.points.append(QPointF(pos))

    def draw(self, p):
        if self.marker:
            c = QColor(self.color)
            c.setAlpha(90)
            pen = QPen(c, self.width * 4)
            pen.setCapStyle(Qt.PenCapStyle.SquareCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        else:
            pen = self._pen()
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(self.points) == 1:
            p.drawPoint(self.points[0])
            return
        path = QPainterPath(self.points[0])
        for pt in self.points[1:]:
            path.lineTo(pt)
        p.drawPath(path)


class MosaicShape(_TwoPoint):
    """Pixela la zona del fondo (captura original)."""

    BLOCK = 10

    def __init__(self, start, background: QPixmap, dpr: float):
        super().__init__(start, QColor(0, 0, 0), 1)
        self.bg = background
        self.dpr = dpr
        self._cache: tuple[QRect, QPixmap] | None = None

    def draw(self, p):
        r = self.rect.toAlignedRect()
        if r.width() < 2 or r.height() < 2:
            return
        if self._cache is None or self._cache[0] != r:
            d = self.dpr
            src = QRect(int(r.x() * d), int(r.y() * d), int(r.width() * d), int(r.height() * d))
            block = max(1, int(self.BLOCK * d))
            piece = self.bg.copy(src)
            piece.setDevicePixelRatio(1)
            small = piece.scaled(max(1, src.width() // block), max(1, src.height() // block),
                                 Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            self._cache = (r, small)
        small = self._cache[1]
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawPixmap(QRectF(r), small, QRectF(small.rect()))
        p.restore()


class RedactShape(_TwoPoint):
    """Tapa la zona con negro opaco. A diferencia del pixelado, no deja información recuperable."""

    def __init__(self, start):
        super().__init__(start, QColor(0, 0, 0), 1)

    def draw(self, p):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.fillRect(self.rect.toAlignedRect(), QColor(0, 0, 0))
        p.restore()


class TextShape(Shape):
    def __init__(self, pos: QPointF, text: str, color, font: QFont):
        super().__init__(color, 1)
        self.pos = QPointF(pos)
        self.text = text
        self.font = QFont(font)

    def draw(self, p):
        p.setPen(self.color)
        p.setFont(self.font)
        p.drawText(QRectF(self.pos.x(), self.pos.y(), 10000, 10000),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.text)

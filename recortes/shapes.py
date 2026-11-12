"""Anotaciones que se dibujan sobre el recorte.

Las formas se tratan como inmutables una vez agregadas: mover o recolorear crea un clon.
Eso simplifica deshacer/rehacer (cada estado es una lista de formas).
"""
from __future__ import annotations

import copy
import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen,
                           QPixmap, QPolygonF)

HIT_TOLERANCE = 6


class Shape:
    recolorable = True

    def __init__(self, color: QColor, width: int):
        self.color = QColor(color)
        self.width = width

    # --- edición ------------------------------------------------------------
    def update(self, pos: QPointF) -> None:  # punto de arrastre actual mientras se dibuja
        pass

    def clone(self) -> "Shape":
        c = copy.copy(self)
        c.color = QColor(self.color)
        return c

    def translated(self, dx: float, dy: float) -> "Shape":
        c = self.clone()
        c._move(dx, dy)
        return c

    def with_style(self, color: QColor | None = None, width: int | None = None) -> "Shape":
        c = self.clone()
        if color is not None and self.recolorable:
            c.color = QColor(color)
        if width is not None:
            c.width = width
        return c

    def _move(self, dx: float, dy: float) -> None:
        raise NotImplementedError

    def is_empty(self) -> bool:
        return False

    # --- geometría ---------------------------------------------------------
    def outline(self) -> QPainterPath:
        """Trazo de la forma; el hit-test usa su contorno engrosado."""
        raise NotImplementedError

    def filled(self) -> bool:
        return False

    def stroke_width(self) -> float:
        return self.width

    def hit(self, pos: QPointF) -> bool:
        path = self.outline()
        if self.filled():
            return path.contains(pos)
        stroker = QPainterPathStroker()
        stroker.setWidth(max(self.stroke_width(), 2) + 2 * HIT_TOLERANCE)
        return stroker.createStroke(path).contains(pos)

    def bounds(self) -> QRectF:
        w = self.stroke_width()
        return self.outline().boundingRect().adjusted(-w, -w, w, w)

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

    def clone(self):
        c = super().clone()
        c.p1, c.p2 = QPointF(self.p1), QPointF(self.p2)
        return c

    def _move(self, dx, dy):
        self.p1 += QPointF(dx, dy)
        self.p2 += QPointF(dx, dy)

    @property
    def rect(self) -> QRectF:
        return QRectF(self.p1, self.p2).normalized()

    def is_empty(self) -> bool:
        return abs(self.p2.x() - self.p1.x()) < 2 and abs(self.p2.y() - self.p1.y()) < 2

    def _rect_path(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        return path


class RectShape(_TwoPoint):
    def outline(self):
        return self._rect_path()

    def draw(self, p):
        pen = self._pen()
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.rect)


class EllipseShape(_TwoPoint):
    def outline(self):
        path = QPainterPath()
        path.addEllipse(self.rect)
        return path

    def draw(self, p):
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(self.rect)


class ArrowShape(_TwoPoint):
    def outline(self):
        path = QPainterPath(self.p1)
        path.lineTo(self.p2)
        return path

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

    def clone(self):
        c = super().clone()
        c.points = [QPointF(pt) for pt in self.points]
        return c

    def _move(self, dx, dy):
        d = QPointF(dx, dy)
        self.points = [pt + d for pt in self.points]

    def stroke_width(self) -> float:
        return self.width * 4 if self.marker else self.width

    def outline(self):
        path = QPainterPath(self.points[0])
        for pt in self.points[1:]:
            path.lineTo(pt)
        if len(self.points) == 1:
            path.lineTo(self.points[0] + QPointF(0.01, 0.01))
        return path

    def draw(self, p):
        if self.marker:
            c = QColor(self.color)
            c.setAlpha(90)
            pen = QPen(c, self.stroke_width())
            pen.setCapStyle(Qt.PenCapStyle.SquareCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        else:
            pen = self._pen()
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(self.points) == 1:
            p.drawPoint(self.points[0])
            return
        p.drawPath(self.outline())


class MosaicShape(_TwoPoint):
    """Pixela la zona del fondo. NO es seguro para texto sensible: usar RedactShape."""

    BLOCK = 10
    recolorable = False

    def __init__(self, start, background: QPixmap, dpr: float):
        super().__init__(start, QColor(0, 0, 0), 1)
        self.bg = background
        self.dpr = dpr
        self._cache: tuple[QRect, QPixmap] | None = None

    def clone(self):
        c = super().clone()
        c._cache = None
        return c

    def with_style(self, color=None, width=None):
        return self.clone()

    def filled(self):
        return True

    def outline(self):
        return self._rect_path()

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

    recolorable = False

    def __init__(self, start):
        super().__init__(start, QColor(0, 0, 0), 1)

    def with_style(self, color=None, width=None):
        return self.clone()

    def filled(self):
        return True

    def outline(self):
        return self._rect_path()

    def draw(self, p):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.fillRect(self.rect.toAlignedRect(), QColor(0, 0, 0))
        p.restore()


TEXT_FLAGS = int((Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop).value)


class TextShape(Shape):
    """Texto (admite varias líneas). `pos` es la esquina superior izquierda."""

    def __init__(self, pos: QPointF, text: str, color, font: QFont):
        super().__init__(color, 1)
        self.pos = QPointF(pos)
        self.text = text
        self.font = QFont(font)

    def clone(self):
        c = super().clone()
        c.pos, c.font = QPointF(self.pos), QFont(self.font)
        return c

    def _move(self, dx, dy):
        self.pos += QPointF(dx, dy)

    def with_style(self, color=None, width=None):
        return super().with_style(color, None)  # el tamaño de texto no cambia con el grosor

    def filled(self):
        return True

    def text_rect(self) -> QRectF:
        br = QFontMetricsF(self.font).boundingRect(QRectF(0, 0, 100000, 100000), TEXT_FLAGS, self.text)
        return QRectF(self.pos, br.size())

    def outline(self):
        path = QPainterPath()
        path.addRect(self.text_rect())
        return path

    def bounds(self):
        return self.text_rect().adjusted(-2, -2, 2, 2)

    def draw(self, p):
        p.setPen(self.color)
        p.setFont(self.font)
        p.drawText(QRectF(self.pos.x(), self.pos.y(), 100000, 100000), TEXT_FLAGS, self.text)


STEP_RADIUS = {2: 11, 4: 14, 7: 19}


class StepShape(Shape):
    """Marcador numerado (①②③) para instructivos."""

    def __init__(self, center: QPointF, number: int, color, width):
        super().__init__(color, width)
        self.center = QPointF(center)
        self.number = number

    def clone(self):
        c = super().clone()
        c.center = QPointF(self.center)
        return c

    def _move(self, dx, dy):
        self.center += QPointF(dx, dy)

    @property
    def radius(self) -> float:
        return STEP_RADIUS.get(self.width, 14)

    def filled(self):
        return True

    def outline(self):
        path = QPainterPath()
        path.addEllipse(self.center, self.radius, self.radius)
        return path

    def bounds(self):
        r = self.radius + 2
        return QRectF(self.center.x() - r, self.center.y() - r, 2 * r, 2 * r)

    def draw(self, p):
        r = self.radius
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
        p.setBrush(self.color)
        p.drawEllipse(self.center, r, r)
        p.setPen(QColor("black") if self.color.lightnessF() > 0.6 else QColor("white"))
        f = QFont()
        f.setPixelSize(round(r * 1.15))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(self.center.x() - r, self.center.y() - r, 2 * r, 2 * r),
                   Qt.AlignmentFlag.AlignCenter, str(self.number))
        p.restore()

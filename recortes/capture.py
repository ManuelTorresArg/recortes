"""Captura de pantalla: overlay de selección, lupa, anotaciones y barra de herramientas."""
from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter,
                         QPainterPath, QPen, QPixmap)
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLineEdit, QToolButton, QWidget

from . import shapes
from .utils import ACCENT, copy_pixmap
from .x11windows import list_window_rects

COLORS = ["#ff3b30", "#ffcc00", "#34c759", "#0a84ff", "#ffffff", "#000000"]
WIDTHS = {"S": 2, "M": 4, "L": 7}
TEXT_PX = {2: 16, 4: 22, 7: 32}
HANDLE = 7


@dataclass
class Screenshot:
    pixmap: QPixmap          # escritorio virtual completo, con devicePixelRatio
    geometry: QRect          # geometría lógica del escritorio virtual
    dpr: float
    screens: list[QRect]     # geometría lógica de cada monitor
    windows: list[QRect]     # ventanas visibles (lógicas, globales), la de arriba primero


def grab_desktop() -> Screenshot:
    screens = QGuiApplication.screens()
    virt = QRect()
    for s in screens:
        virt = virt.united(s.geometry())
    dpr = max(s.devicePixelRatio() for s in screens)
    canvas = QPixmap(round(virt.width() * dpr), round(virt.height() * dpr))
    canvas.setDevicePixelRatio(dpr)
    canvas.fill(Qt.GlobalColor.black)
    p = QPainter(canvas)
    for s in screens:
        g = s.geometry()
        p.drawPixmap(QRect(g.topLeft() - virt.topLeft(), g.size()), s.grabWindow(0))
    p.end()
    windows = [QRect(round(x / dpr), round(y / dpr), round(w / dpr), round(h / dpr)).intersected(virt)
               for x, y, w, h in list_window_rects()]
    return Screenshot(canvas, virt, dpr, [s.geometry() for s in screens],
                      [w for w in windows if not w.isEmpty()])


def _dot_icon(diameter: int) -> QIcon:
    pm = QPixmap(20, 20)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#eeeeee"))
    p.drawEllipse(QPointF(10, 10), diameter / 2, diameter / 2)
    p.end()
    return QIcon(pm)


class ToolBar(QFrame):
    toolChanged = pyqtSignal(object)      # str | None
    colorChanged = pyqtSignal(QColor)
    widthChanged = pyqtSignal(int)
    action = pyqtSignal(str)

    TOOLS = [("rect", "▭", "Rectángulo (R)"), ("ellipse", "◯", "Elipse (E)"),
             ("arrow", "➜", "Flecha (A)"), ("pen", "✎", "Lápiz (P)"),
             ("marker", "▌", "Resaltador (M)"), ("text", "T", "Texto (T)"),
             ("mosaic", "▦", "Pixelar (X) — no es seguro para datos sensibles"),
             ("redact", "■", "Tapar en negro sólido (B) — usar para datos sensibles")]
    ACTIONS = [("undo", "↶", "Deshacer (Ctrl+Z)"), ("pin", "📌", "Fijar en pantalla (F3 / Ctrl+T)"),
               ("save", "💾", "Guardar (Ctrl+S)"), ("cancel", "✕", "Cancelar (Esc)"),
               ("copy", "✓", "Copiar al portapapeles (Enter / Ctrl+C)")]

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("tb")
        self.setStyleSheet("""
            QFrame#tb { background: #262626; border: 1px solid #4a4a4a; border-radius: 6px; }
            QToolButton { color: #eeeeee; background: transparent; border: none; border-radius: 4px;
                          min-width: 28px; min-height: 28px; font-size: 16px; }
            QToolButton:hover { background: #3d3d3d; }
            QToolButton:checked { background: #1e6fd9; }
            QFrame#sep { background: #4a4a4a; }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(2)
        self.tool_buttons: dict[str, QToolButton] = {}
        for key, label, tip in self.TOOLS:
            b = self._button(label, tip, checkable=True)
            b.clicked.connect(lambda _=False, k=key: self.select_tool(k, toggle=True))
            self.tool_buttons[key] = b
            lay.addWidget(b)
        lay.addWidget(self._sep())
        self.color_buttons: list[QToolButton] = []
        for c in COLORS:
            b = self._button("", f"Color {c}", checkable=True)
            b.setStyleSheet(f"QToolButton {{ background: {c}; min-width: 16px; min-height: 16px;"
                            f" max-width: 16px; max-height: 16px; border: 2px solid #555; border-radius: 10px; }}"
                            f" QToolButton:checked {{ border: 2px solid white; }}")
            b.clicked.connect(lambda _=False, c=c, b=b: self._pick_color(c, b))
            self.color_buttons.append(b)
            lay.addWidget(b)
        self.color_buttons[0].setChecked(True)
        lay.addWidget(self._sep())
        self.width_buttons: dict[int, QToolButton] = {}
        for name, w in WIDTHS.items():
            b = self._button("", f"Grosor {name}", checkable=True)
            b.setIcon(_dot_icon(3 + w * 1.4))
            b.clicked.connect(lambda _=False, w=w: self._pick_width(w))
            self.width_buttons[w] = b
            lay.addWidget(b)
        self.width_buttons[WIDTHS["M"]].setChecked(True)
        lay.addWidget(self._sep())
        for key, label, tip in self.ACTIONS:
            b = self._button(label, tip)
            if key == "copy":
                b.setStyleSheet("QToolButton { color: #4cd964; font-weight: bold; }")
            b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            lay.addWidget(b)
        self.adjustSize()

    def _button(self, text, tip, checkable=False) -> QToolButton:
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setCursor(Qt.CursorShape.ArrowCursor)
        return b

    def _sep(self) -> QFrame:
        s = QFrame(self)
        s.setObjectName("sep")
        s.setFixedSize(1, 22)
        return s

    def select_tool(self, key: str | None, toggle=False):
        current = next((k for k, b in self.tool_buttons.items() if b.isChecked() and k != key), None)
        if toggle and key and not self.tool_buttons[key].isChecked():
            key = None  # se volvió a hacer clic sobre la herramienta activa
        for k, b in self.tool_buttons.items():
            b.setChecked(k == key)
        if key != current or toggle:
            self.toolChanged.emit(key)

    def _pick_color(self, c, button):
        for b in self.color_buttons:
            b.setChecked(b is button)
        self.colorChanged.emit(QColor(c))

    def _pick_width(self, w):
        for k, b in self.width_buttons.items():
            b.setChecked(k == w)
        self.widthChanged.emit(w)


class _TextEdit(QLineEdit):
    """Campo de texto que consume Enter/Esc.

    QLineEdit ignora esas teclas y las deja subir al overlay, que las interpretaría como
    "copiar y cerrar" o "salir".
    """
    committed = pyqtSignal()
    cancelled = pyqtSignal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            e.accept()
            self.committed.emit()
        elif e.key() == Qt.Key.Key_Escape:
            e.accept()
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class CaptureOverlay(QWidget):
    pinRequested = pyqtSignal(QPixmap, QPoint)
    saveRequested = pyqtSignal(QPixmap)
    finished = pyqtSignal()

    TOOL_KEYS = {Qt.Key.Key_R: "rect", Qt.Key.Key_E: "ellipse", Qt.Key.Key_A: "arrow",
                 Qt.Key.Key_P: "pen", Qt.Key.Key_M: "marker", Qt.Key.Key_T: "text",
                 Qt.Key.Key_X: "mosaic", Qt.Key.Key_B: "redact"}

    def __init__(self, shot: Screenshot):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.X11BypassWindowManagerHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.bg = shot.pixmap
        self.img = shot.pixmap.toImage()
        self.dpr = shot.dpr
        self.virt = shot.geometry
        off = shot.geometry.topLeft()
        self.screen_rects = [r.translated(-off) for r in shot.screens]
        self.window_rects = [r.translated(-off) for r in shot.windows]
        self.setGeometry(self.virt)

        self.sel: QRect | None = None
        self.hover_rect: QRect | None = None
        self.drag: str | None = None          # new | move | resize | draw
        self.handle: str | None = None
        self.origin = QPoint()
        self.orig_sel = QRect()
        self.cursor_pos = QCursor.pos() - off

        self.shapes: list[shapes.Shape] = []
        self.current: shapes.Shape | None = None
        self.tool: str | None = None
        self.color = QColor(COLORS[0])
        self.pen_width = WIDTHS["M"]
        self.text_edit: QLineEdit | None = None
        self._done = False

        self.toolbar = ToolBar(self)
        self.toolbar.hide()
        self.toolbar.toolChanged.connect(self._set_tool)
        self.toolbar.colorChanged.connect(lambda c: setattr(self, "color", c))
        self.toolbar.widthChanged.connect(lambda w: setattr(self, "pen_width", w))
        self.toolbar.action.connect(self._on_action)

    # --- ciclo de vida ----------------------------------------------------
    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.grabKeyboard()
        self._update_hover()
        self.update()

    def _finish(self):
        if self._done:
            return
        self._done = True
        self.releaseKeyboard()
        self.close()

    def closeEvent(self, e):
        self.finished.emit()
        super().closeEvent(e)

    # --- geometría --------------------------------------------------------
    def _handle_points(self, r: QRect) -> dict[str, QPoint]:
        cx, cy = r.center().x(), r.center().y()
        x1, y1, x2, y2 = r.left(), r.top(), r.left() + r.width(), r.top() + r.height()
        return {"tl": QPoint(x1, y1), "t": QPoint(cx, y1), "tr": QPoint(x2, y1), "r": QPoint(x2, cy),
                "br": QPoint(x2, y2), "b": QPoint(cx, y2), "bl": QPoint(x1, y2), "l": QPoint(x1, cy)}

    def _hit_handle(self, pos: QPoint) -> str | None:
        if not self.sel:
            return None
        for name, pt in self._handle_points(self.sel).items():
            if abs(pos.x() - pt.x()) <= HANDLE and abs(pos.y() - pt.y()) <= HANDLE:
                return name
        return None

    @staticmethod
    def _rect_from(x1, y1, x2, y2) -> QRect:
        return QRect(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    def _clamp(self, pos: QPoint) -> QPoint:
        return QPoint(min(max(pos.x(), 0), self.width()), min(max(pos.y(), 0), self.height()))

    def _update_hover(self):
        self.hover_rect = None
        if self.sel is not None:
            return
        pos = self.cursor_pos
        for r in self.window_rects:
            if r.contains(pos):
                self.hover_rect = r
                return
        for r in self.screen_rects:
            if r.contains(pos):
                self.hover_rect = r
                return

    def _place_toolbar(self):
        if not self.sel or self.drag:
            self.toolbar.hide()
            return
        tb = self.toolbar
        tb.adjustSize()
        w, h = tb.width(), tb.height()
        x = self.sel.left() + self.sel.width() - w
        y = self.sel.top() + self.sel.height() + 6
        if y + h > self.height():
            y = self.sel.top() - h - 6
            if y < 0:
                y = self.sel.top() + self.sel.height() - h - 6
        x = max(0, min(x, self.width() - w))
        tb.move(x, y)
        tb.show()
        tb.raise_()

    def _update_cursor(self, pos: QPoint):
        h = self._hit_handle(pos) if not self.drag else self.handle
        cursors = {"tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
                   "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
                   "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
                   "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor}
        if h and self.drag in (None, "resize"):
            self.setCursor(cursors[h])
        elif self.sel and self.sel.contains(pos) and self.drag != "new":
            if self.tool == "text":
                self.setCursor(Qt.CursorShape.IBeamCursor)
            elif self.tool:
                self.setCursor(Qt.CursorShape.CrossCursor)
            else:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    # --- mouse ------------------------------------------------------------
    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        self.cursor_pos = pos
        if self.text_edit:
            self._commit_text()
            return
        if e.button() == Qt.MouseButton.RightButton:
            if self.sel is not None:
                self._reset_selection()
            else:
                self._finish()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.sel is None:
            self.drag = "new"
            self.origin = pos
            self.sel = QRect(pos, QSize(0, 0))
        else:
            h = self._hit_handle(pos)
            if h:
                self.drag, self.handle, self.orig_sel = "resize", h, QRect(self.sel)
            elif self.sel.contains(pos):
                if self.tool == "text":
                    self._start_text(pos)
                elif self.tool:
                    self.drag = "draw"
                    self.current = self._new_shape(QPointF(pos))
                else:
                    self.drag, self.origin, self.orig_sel = "move", pos, QRect(self.sel)
            elif not self.shapes:
                self.drag = "new"
                self.origin = pos
                self.sel = QRect(pos, QSize(0, 0))
        self._place_toolbar()
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        self.cursor_pos = pos
        if self.drag == "new":
            p = self._clamp(pos)
            self.sel = self._rect_from(self.origin.x(), self.origin.y(), p.x(), p.y())
        elif self.drag == "move":
            r = QRect(self.orig_sel)
            r.moveTo(self.orig_sel.topLeft() + pos - self.origin)
            r.moveLeft(max(0, min(r.left(), self.width() - r.width())))
            r.moveTop(max(0, min(r.top(), self.height() - r.height())))
            self.sel = r
        elif self.drag == "resize":
            p = self._clamp(pos)
            o = self.orig_sel
            x1, y1, x2, y2 = o.left(), o.top(), o.left() + o.width(), o.top() + o.height()
            if "l" in self.handle:
                x1 = p.x()
            if "r" in self.handle:
                x2 = p.x()
            if "t" in self.handle:
                y1 = p.y()
            if "b" in self.handle:
                y2 = p.y()
            self.sel = self._rect_from(x1, y1, x2, y2)
        elif self.drag == "draw" and self.current:
            self.current.update(QPointF(pos))
        else:
            self._update_hover()
        self._update_cursor(pos)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.drag:
            return
        if self.drag == "new" and self.sel.width() < 4 and self.sel.height() < 4:
            # clic simple: toma la ventana/monitor resaltado
            self.sel = QRect(self.hover_rect) if self.hover_rect else None
        elif self.drag == "draw" and self.current:
            self.shapes.append(self.current)
            self.current = None
        if self.sel is not None and self.sel.isEmpty():
            self.sel = None
        self.drag, self.handle = None, None
        self._update_hover()
        self._place_toolbar()
        self._update_cursor(e.position().toPoint())
        self.update()

    def mouseDoubleClickEvent(self, e):
        if (e.button() == Qt.MouseButton.LeftButton and self.sel and not self.tool
                and self.sel.contains(e.position().toPoint())):
            self._copy()

    def _reset_selection(self):
        self.sel = None
        self.shapes.clear()
        self.current = None
        self.toolbar.select_tool(None)
        self.toolbar.hide()
        self._update_hover()
        self.update()

    # --- herramientas -----------------------------------------------------
    def _set_tool(self, tool):
        self.tool = tool
        self._update_cursor(self.cursor_pos)

    def _new_shape(self, pos: QPointF) -> shapes.Shape:
        c, w = self.color, self.pen_width
        return {
            "rect": lambda: shapes.RectShape(pos, c, w),
            "ellipse": lambda: shapes.EllipseShape(pos, c, w),
            "arrow": lambda: shapes.ArrowShape(pos, c, w),
            "pen": lambda: shapes.PenShape(pos, c, w),
            "marker": lambda: shapes.PenShape(pos, c, w, marker=True),
            "mosaic": lambda: shapes.MosaicShape(pos, self.bg, self.dpr),
            "redact": lambda: shapes.RedactShape(pos),
        }[self.tool]()

    def _text_font(self) -> QFont:
        f = QFont()
        f.setPixelSize(TEXT_PX.get(self.pen_width, 22))
        return f

    def _start_text(self, pos: QPoint):
        font = self._text_font()
        fm = QFontMetrics(font)
        edit = _TextEdit(self)
        edit.setFont(font)
        edit.setFrame(False)
        edit.setTextMargins(0, 0, 0, 0)
        edit.setStyleSheet(f"QLineEdit {{ background: rgba(255,255,255,40); color: {self.color.name()};"
                           f" border: 1px dashed {self.color.name()}; padding: 0px; }}")
        edit.setFixedHeight(fm.height() + 4)
        edit.setMinimumWidth(40)
        edit.resize(40, fm.height() + 4)
        edit.move(pos.x(), pos.y() - edit.height() // 2)

        def grow(text):
            edit.resize(max(40, fm.horizontalAdvance(text) + 16), edit.height())
        edit.textChanged.connect(grow)
        edit.committed.connect(self._commit_text)
        edit.cancelled.connect(lambda: self._commit_text(cancel=True))
        edit.show()
        self.releaseKeyboard()
        edit.setFocus()
        edit.grabKeyboard()
        self.text_edit = edit

    def _commit_text(self, cancel=False):
        edit, self.text_edit = self.text_edit, None
        if edit is None:
            return
        edit.releaseKeyboard()
        text = edit.text()
        if text.strip() and not cancel:
            # QLineEdit deja ~2px de margen interno + 1px de borde
            pos = QPointF(edit.x() + 3, edit.y() + (edit.height() - QFontMetrics(edit.font()).height()) / 2)
            self.shapes.append(shapes.TextShape(pos, text, self.color, edit.font()))
        edit.deleteLater()
        self.grabKeyboard()
        self.setFocus()
        self.update()

    # --- acciones ---------------------------------------------------------
    def _on_action(self, name):
        {"undo": self._undo, "pin": self._pin, "save": self._save,
         "cancel": self._finish, "copy": self._copy}[name]()

    def _undo(self):
        if self.shapes:
            self.shapes.pop()
            self.update()

    def render_selection(self) -> QPixmap:
        r, d = self.sel, self.dpr
        out = QPixmap(round(r.width() * d), round(r.height() * d))
        out.setDevicePixelRatio(d)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(QRectF(0, 0, r.width(), r.height()), self.bg,
                     QRectF(r.x() * d, r.y() * d, r.width() * d, r.height() * d))
        p.translate(-r.x(), -r.y())
        for s in self.shapes:
            s.draw(p)
        p.end()
        return out

    def _copy(self):
        if self.sel:
            copy_pixmap(self.render_selection())
            self._finish()

    def _pin(self):
        if self.sel:
            pm = self.render_selection()
            pos = self.virt.topLeft() + self.sel.topLeft()
            self._finish()
            self.pinRequested.emit(pm, pos)

    def _save(self):
        if self.sel:
            pm = self.render_selection()
            self._finish()
            self.saveRequested.emit(pm)

    # --- teclado ----------------------------------------------------------
    def keyPressEvent(self, e):
        k = e.key()
        mods = e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if self.text_edit:
            if k == Qt.Key.Key_Escape:
                self._commit_text(cancel=True)
            return
        if k == Qt.Key.Key_Escape:
            self._finish()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or (ctrl and k == Qt.Key.Key_C and self.sel):
            self._copy()
        elif ctrl and k == Qt.Key.Key_S:
            self._save()
        elif k == Qt.Key.Key_F3 or (ctrl and k == Qt.Key.Key_T):
            self._pin()
        elif ctrl and k == Qt.Key.Key_Z:
            self._undo()
        elif k == Qt.Key.Key_C and not self.sel:
            color = self.img.pixelColor(self._phys(self.cursor_pos))
            QApplication.clipboard().setText(color.name().upper())
            self._finish()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = 10 if mods & Qt.KeyboardModifier.ShiftModifier else 1
            dx = {Qt.Key.Key_Left: -step, Qt.Key.Key_Right: step}.get(k, 0)
            dy = {Qt.Key.Key_Up: -step, Qt.Key.Key_Down: step}.get(k, 0)
            if self.sel and not self.drag:
                r = self.sel.translated(dx, dy)
                r.moveLeft(max(0, min(r.left(), self.width() - r.width())))
                r.moveTop(max(0, min(r.top(), self.height() - r.height())))
                self.sel = r
                self._place_toolbar()
            else:
                QCursor.setPos(QCursor.pos() + QPoint(dx, dy))
                self.cursor_pos = self.mapFromGlobal(QCursor.pos())
                self._update_hover()
            self.update()
        elif self.sel and not ctrl and k in self.TOOL_KEYS:
            self.toolbar.select_tool(self.TOOL_KEYS[k], toggle=False)
            self.tool = self.TOOL_KEYS[k]
        else:
            super().keyPressEvent(e)

    # --- dibujo -----------------------------------------------------------
    def _phys(self, pos: QPoint) -> QPoint:
        return QPoint(min(int(pos.x() * self.dpr), self.img.width() - 1),
                      min(int(pos.y() * self.dpr), self.img.height() - 1))

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(QPoint(0, 0), self.bg)
        focus = self.sel if self.sel is not None else self.hover_rect
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        if focus is not None:
            shade.addRect(QRectF(focus))
        p.fillPath(shade, QColor(0, 0, 0, 115))

        if self.sel is not None:
            p.save()
            p.setClipRect(self.sel)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for s in self.shapes + ([self.current] if self.current else []):
                s.draw(p)
            p.restore()
            p.setPen(QPen(ACCENT, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.sel.adjusted(0, 0, -1, -1))
            if self.drag != "draw":
                p.setBrush(ACCENT)
                p.setPen(QPen(QColor("white"), 1))
                for pt in self._handle_points(self.sel).values():
                    p.drawRect(QRect(pt.x() - 3, pt.y() - 3, 6, 6))
            self._draw_size_label(p)
        elif self.hover_rect is not None:
            p.setPen(QPen(ACCENT, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.hover_rect.adjusted(1, 1, -2, -2))

        if self.sel is None or self.drag in ("new", "resize"):
            self._draw_magnifier(p, self.cursor_pos)

    def _draw_size_label(self, p: QPainter):
        r = self.sel
        text = f"{round(r.width() * self.dpr)} × {round(r.height() * self.dpr)}"
        fm = p.fontMetrics()
        box = QRect(r.left(), r.top() - 24, fm.horizontalAdvance(text) + 12, 20)
        if box.top() < 0:
            box.moveTop(r.top() + 4)
            box.moveLeft(r.left() + 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 180))
        p.drawRoundedRect(box, 3, 3)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_magnifier(self, p: QPainter, cur: QPoint):
        cells, zoom = 17, 7
        size = cells * zoom
        info_h = 42
        x, y = cur.x() + 22, cur.y() + 22
        if x + size > self.width():
            x = cur.x() - 22 - size
        if y + size + info_h > self.height():
            y = cur.y() - 22 - size - info_h
        box = QRect(x, y, size, size)
        phys = self._phys(cur)
        half = cells // 2
        sample = self.img.copy(QRect(phys.x() - half, phys.y() - half, cells, cells))
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.fillRect(box, QColor("black"))
        p.drawImage(QRectF(box), sample)
        c0 = half * zoom
        cross = QColor(30, 144, 255, 110)
        p.fillRect(QRect(x, y + c0, size, zoom), cross)
        p.fillRect(QRect(x + c0, y, zoom, size), cross)
        p.setPen(QPen(QColor("white"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRect(x + c0, y + c0, zoom - 1, zoom - 1))
        p.setPen(QPen(QColor(255, 255, 255, 200), 1))
        p.drawRect(box.adjusted(0, 0, -1, -1))

        color = self.img.pixelColor(phys)
        info = QRect(x, y + size, size, info_h)
        p.fillRect(info, QColor(0, 0, 0, 200))
        p.fillRect(QRect(info.left() + 6, info.top() + 6, 12, 12), color)
        p.setPen(QColor("white"))
        f = p.font()
        f.setPixelSize(11)
        p.setFont(f)
        p.drawText(QRect(info.left() + 22, info.top() + 4, size - 26, 16), Qt.AlignmentFlag.AlignVCenter,
                   f"RGB {color.red()},{color.green()},{color.blue()}")
        p.drawText(QRect(info.left() + 6, info.top() + 22, size - 12, 16), Qt.AlignmentFlag.AlignVCenter,
                   f"{color.name().upper()}  ({phys.x()},{phys.y()})")
        p.restore()

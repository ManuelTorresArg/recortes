"""Captura de pantalla: overlay de selección, lupa, anotaciones y barra de herramientas.

El mismo overlay se usa en modo "fijo" (fixed=QRect) para anotar un recorte ya fijado:
la selección no se puede cambiar y ✓ aplica los cambios en lugar de copiar.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QPlainTextEdit, QToolButton, QWidget

from . import shapes
from .utils import ACCENT, copy_pixmap
from .x11windows import list_window_rects

COLORS = ["#ff3b30", "#ffcc00", "#34c759", "#0a84ff", "#ffffff", "#000000"]
WIDTHS = {"S": 2, "M": 4, "L": 7}
TEXT_PX = {2: 16, 4: 22, 7: 32}
HANDLE = 7
TEXT_INSET = 3  # borde (1px) + margen del documento (2px) del editor de texto


@dataclass
class Screenshot:
    pixmap: QPixmap          # escritorio virtual completo, con devicePixelRatio
    geometry: QRect          # geometría lógica del escritorio virtual
    dpr: float
    screens: list[QRect]     # geometría lógica de cada monitor
    windows: list[QRect]     # ventanas visibles (lógicas, globales), la de arriba primero


def _virtual_geometry() -> tuple[QRect, float, list[QRect]]:
    screens = QGuiApplication.screens()
    virt = QRect()
    for s in screens:
        virt = virt.united(s.geometry())
    return virt, max(s.devicePixelRatio() for s in screens), [s.geometry() for s in screens]


def grab_desktop() -> Screenshot:
    from . import wayland

    virt, dpr, screen_rects = _virtual_geometry()
    canvas = QPixmap(round(virt.width() * dpr), round(virt.height() * dpr))
    canvas.setDevicePixelRatio(dpr)
    canvas.fill(Qt.GlobalColor.black)
    p = QPainter(canvas)
    windows: list[QRect] = []
    if wayland.is_wayland():
        path = wayland.portal_screenshot()
        if path:
            img = QImage(path)
            wayland.discard_portal_file(path)
            p.drawImage(QRect(QPoint(0, 0), virt.size()), img)
    else:
        for s in QGuiApplication.screens():
            g = s.geometry()
            p.drawPixmap(QRect(g.topLeft() - virt.topLeft(), g.size()), s.grabWindow(0))
        windows = [QRect(round(x / dpr), round(y / dpr), round(w / dpr), round(h / dpr)).intersected(virt)
                   for x, y, w, h in list_window_rects()]
    p.end()
    return Screenshot(canvas, virt, dpr, screen_rects, [w for w in windows if not w.isEmpty()])


def _dot_icon(diameter: float) -> QIcon:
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
    toolChanged = Signal(object)      # str | None
    colorChanged = Signal(QColor)
    widthChanged = Signal(int)
    action = Signal(str)

    TOOLS = [("rect", "▭", "Rectángulo (R)"), ("ellipse", "◯", "Elipse (E)"),
             ("arrow", "➜", "Flecha (A)"), ("pen", "✎", "Lápiz (P)"),
             ("marker", "▌", "Resaltador (M)"), ("text", "T", "Texto (T) — Shift+Enter: nueva línea"),
             ("step", "①", "Numeración (N)"),
             ("mosaic", "▦", "Pixelar (X) — no es seguro para datos sensibles"),
             ("redact", "■", "Tapar en negro sólido (B) — usar para datos sensibles")]
    ACTIONS = [("undo", "↶", "Deshacer (Ctrl+Z) · Rehacer: Ctrl+Y"),
               ("ocr", "Aa", "Extraer texto (OCR) al portapapeles"),
               ("pin", "📌", "Fijar en pantalla (F3 / Ctrl+T)"),
               ("save", "💾", "Guardar (Ctrl+S)"), ("cancel", "✕", "Cancelar (Esc)"),
               ("copy", "✓", "Copiar al portapapeles (Enter / Ctrl+C)")]

    def __init__(self, parent, edit_mode: bool = False):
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
        self.action_buttons: dict[str, QToolButton] = {}
        for key, label, tip in self.ACTIONS:
            if edit_mode and key in ("ocr", "pin", "save"):
                continue
            if edit_mode and key == "copy":
                tip = "Aplicar cambios (Enter)"
            b = self._button(label, tip)
            if key == "copy":
                b.setStyleSheet("QToolButton { color: #4cd964; font-weight: bold; }")
            elif key == "ocr":
                b.setStyleSheet("QToolButton { font-size: 13px; font-weight: bold; }")
            b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            self.action_buttons[key] = b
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
        if toggle and key and not self.tool_buttons[key].isChecked():
            key = None  # se volvió a hacer clic sobre la herramienta activa
        for k, b in self.tool_buttons.items():
            b.setChecked(k == key)
        self.toolChanged.emit(key)

    def _pick_color(self, c, button):
        for b in self.color_buttons:
            b.setChecked(b is button)
        self.colorChanged.emit(QColor(c))

    def _pick_width(self, w):
        for k, b in self.width_buttons.items():
            b.setChecked(k == w)
        self.widthChanged.emit(w)


class TextEditor(QPlainTextEdit):
    """Editor de texto en línea. Enter confirma, Shift+Enter agrega línea, Esc cancela.

    Consume Enter/Esc: si las dejara pasar, el overlay las interpretaría como
    "copiar y cerrar" o "salir".
    """
    committed = Signal()
    cancelled = Signal()

    def __init__(self, parent, font: QFont, color: QColor, text: str = ""):
        super().__init__(parent)
        self.setFont(font)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.document().setDocumentMargin(TEXT_INSET - 1)
        self.set_color(color)
        self.textChanged.connect(self._fit)
        self.setPlainText(text)
        self.moveCursor(self.textCursor().MoveOperation.End)
        self._fit()

    def set_color(self, color: QColor):
        self.color = QColor(color)
        c = color.name()
        self.setStyleSheet(f"QPlainTextEdit {{ background: rgba(255,255,255,40); color: {c};"
                           f" border: 1px dashed {c}; padding: 0px; }}")

    def _fit(self):
        fm = QFontMetricsF(self.font())
        lines = (self.toPlainText() or " ").split("\n")
        w = max(fm.horizontalAdvance(line) for line in lines)
        h = fm.lineSpacing() * len(lines)
        pad = 2 * TEXT_INSET
        self.resize(int(w + pad + 14), int(h + pad + 2))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            e.accept()
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
            else:
                self.committed.emit()
        elif e.key() == Qt.Key.Key_Escape:
            e.accept()
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class CaptureOverlay(QWidget):
    pinRequested = Signal(QPixmap, QPoint)
    saveRequested = Signal(QPixmap)
    ocrRequested = Signal(QPixmap)
    captured = Signal(QPixmap, QRect)     # cada salida (copiar/guardar/fijar/OCR), para el historial
    editFinished = Signal(QPixmap)        # modo fijo: imagen anotada
    finished = Signal()

    TOOL_KEYS = {Qt.Key.Key_R: "rect", Qt.Key.Key_E: "ellipse", Qt.Key.Key_A: "arrow",
                 Qt.Key.Key_P: "pen", Qt.Key.Key_M: "marker", Qt.Key.Key_T: "text",
                 Qt.Key.Key_N: "step", Qt.Key.Key_X: "mosaic", Qt.Key.Key_B: "redact"}

    def __init__(self, shot: Screenshot, history_rects: list[QRect] | None = None, fixed: QRect | None = None):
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
        self.history_rects = [r.translated(-off).intersected(QRect(QPoint(0, 0), shot.geometry.size()))
                              for r in (history_rects or [])]
        self.history_rects = [r for r in self.history_rects if not r.isEmpty()]
        self.history_index = -1
        self.setGeometry(self.virt)

        self.fixed = fixed is not None
        self.sel: QRect | None = fixed.translated(-off) if fixed is not None else None
        self.hover_rect: QRect | None = None
        self.drag: str | None = None          # new | move | resize | draw | shape
        self.handle: str | None = None
        self.origin = QPoint()
        self.orig_sel = QRect()
        self.cursor_pos = QCursor.pos() - off

        self.shapes: list[shapes.Shape] = []
        self.undo_stack: list[list[shapes.Shape]] = []
        self.redo_stack: list[list[shapes.Shape]] = []
        self.selected: int | None = None      # índice de la forma seleccionada
        self._drag_shape: shapes.Shape | None = None
        self._pre_drag: list[shapes.Shape] | None = None
        self.current: shapes.Shape | None = None
        self.tool: str | None = None
        self.color = QColor(COLORS[0])
        self.pen_width = WIDTHS["M"]
        self.text_edit: TextEditor | None = None
        self.editing_index: int | None = None
        self._done = False

        self.toolbar = ToolBar(self, edit_mode=self.fixed)
        self.toolbar.hide()
        self.toolbar.toolChanged.connect(self._set_tool)
        self.toolbar.colorChanged.connect(self._set_color)
        self.toolbar.widthChanged.connect(self._set_width)
        self.toolbar.action.connect(self._on_action)

    # --- ciclo de vida ----------------------------------------------------
    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.grabKeyboard()
        self._update_hover()
        self._place_toolbar()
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

    # --- historial de anotaciones (deshacer/rehacer) -------------------------
    def _commit(self, new_shapes: list[shapes.Shape]):
        self.undo_stack.append(self.shapes)
        self.redo_stack.clear()
        self.shapes = new_shapes

    def _undo(self):
        if self.text_edit or not self.undo_stack:
            return
        self.redo_stack.append(self.shapes)
        self.shapes = self.undo_stack.pop()
        self.selected = None
        self.update()

    def _redo(self):
        if self.text_edit or not self.redo_stack:
            return
        self.undo_stack.append(self.shapes)
        self.shapes = self.redo_stack.pop()
        self.selected = None
        self.update()

    def _shape_at(self, pos: QPoint) -> int | None:
        pt = QPointF(pos)
        for i in range(len(self.shapes) - 1, -1, -1):
            if self.shapes[i].hit(pt):
                return i
        return None

    def _delete_selected(self):
        if self.selected is not None:
            new = list(self.shapes)
            del new[self.selected]
            self._commit(new)
            self.selected = None
            self.update()

    # --- geometría --------------------------------------------------------
    def _handle_points(self, r: QRect) -> dict[str, QPoint]:
        cx, cy = r.center().x(), r.center().y()
        x1, y1, x2, y2 = r.left(), r.top(), r.left() + r.width(), r.top() + r.height()
        return {"tl": QPoint(x1, y1), "t": QPoint(cx, y1), "tr": QPoint(x2, y1), "r": QPoint(x2, cy),
                "br": QPoint(x2, y2), "b": QPoint(cx, y2), "bl": QPoint(x1, y2), "l": QPoint(x1, cy)}

    def _hit_handle(self, pos: QPoint) -> str | None:
        if not self.sel or self.fixed:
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
        for r in self.window_rects + self.screen_rects:
            if r.contains(pos):
                self.hover_rect = r
                return

    def _place_toolbar(self):
        if not self.sel or self.drag in ("new", "move", "resize"):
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
        elif self.drag == "shape":
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self.sel and self.sel.contains(pos) and self.drag != "new":
            idx = self._shape_at(pos) if not self.drag else None
            if idx is not None and (self.tool is None or idx == self.selected):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            elif self.tool == "text":
                self.setCursor(Qt.CursorShape.IBeamCursor)
            elif self.tool:
                self.setCursor(Qt.CursorShape.CrossCursor)
            elif self.fixed:
                self.setCursor(Qt.CursorShape.ArrowCursor)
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
            if self.sel is not None and not self.fixed:
                self._reset_selection()
            else:
                self._finish()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.sel is None:
            self._begin_new_selection(pos)
        else:
            h = self._hit_handle(pos)
            if h:
                self.drag, self.handle, self.orig_sel = "resize", h, QRect(self.sel)
            elif self.sel.contains(pos):
                self._press_inside(pos)
            elif not self.shapes and not self.fixed:
                self._begin_new_selection(pos)
        self._place_toolbar()
        self.update()

    def _begin_new_selection(self, pos: QPoint):
        self.drag = "new"
        self.origin = pos
        self.sel = QRect(pos, QSize(0, 0))
        self.history_index = -1

    def _press_inside(self, pos: QPoint):
        idx = self._shape_at(pos)
        if self.tool == "text" and idx is not None and isinstance(self.shapes[idx], shapes.TextShape):
            self._start_text(pos, existing=idx)
        elif idx is not None and (self.tool is None or idx == self.selected):
            self.selected = idx
            self.drag, self.origin = "shape", pos
            self._drag_shape = self.shapes[idx]
            self._pre_drag = list(self.shapes)
        elif self.tool == "text":
            self.selected = None
            self._start_text(pos)
        elif self.tool == "step":
            n = 1 + max((s.number for s in self.shapes if isinstance(s, shapes.StepShape)), default=0)
            self._commit(self.shapes + [shapes.StepShape(QPointF(pos), n, self.color, self.pen_width)])
            self.selected = len(self.shapes) - 1
        elif self.tool:
            self.selected = None
            self.drag = "draw"
            self.current = self._new_shape(QPointF(pos))
        else:
            self.selected = None
            if not self.fixed:
                self.drag, self.origin, self.orig_sel = "move", pos, QRect(self.sel)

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
        elif self.drag == "shape" and self._drag_shape is not None:
            d = pos - self.origin
            self.shapes = list(self.shapes)
            self.shapes[self.selected] = self._drag_shape.translated(d.x(), d.y())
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
            if not self.current.is_empty():
                self._commit(self.shapes + [self.current])
                self.selected = len(self.shapes) - 1
            self.current = None
        elif self.drag == "shape":
            if self._pre_drag is not None and self.shapes[self.selected] is not self._drag_shape:
                self.undo_stack.append(self._pre_drag)
                self.redo_stack.clear()
            self._drag_shape, self._pre_drag = None, None
        if self.sel is not None and self.sel.isEmpty():
            self.sel = None
        self.drag, self.handle = None, None
        self._update_hover()
        self._place_toolbar()
        self._update_cursor(e.position().toPoint())
        self.update()

    def mouseDoubleClickEvent(self, e):
        pos = e.position().toPoint()
        if e.button() != Qt.MouseButton.LeftButton or not self.sel or self.text_edit:
            return
        idx = self._shape_at(pos)
        if idx is not None and isinstance(self.shapes[idx], shapes.TextShape):
            self._start_text(pos, existing=idx)
        elif not self.tool and idx is None and self.sel.contains(pos):
            self._copy()

    def _reset_selection(self):
        self.sel = None
        self.shapes.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selected = None
        self.current = None
        self.toolbar.select_tool(None)
        self.toolbar.hide()
        self._update_hover()
        self.update()

    # --- herramientas -----------------------------------------------------
    def _set_tool(self, tool):
        self.tool = tool
        self._update_cursor(self.cursor_pos)

    def _set_color(self, color: QColor):
        self.color = QColor(color)
        if self.text_edit:
            self.text_edit.set_color(self.color)
        elif self.selected is not None:
            self._restyle_selected(color=self.color)

    def _set_width(self, width: int):
        self.pen_width = width
        if self.selected is not None and not self.text_edit:
            self._restyle_selected(width=width)

    def _restyle_selected(self, color=None, width=None):
        new = list(self.shapes)
        new[self.selected] = new[self.selected].with_style(color, width)
        self._commit(new)
        self.update()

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

    def _start_text(self, pos: QPoint, existing: int | None = None):
        if existing is not None:
            shape = self.shapes[existing]
            edit = TextEditor(self, shape.font, shape.color, shape.text)
            edit.move((shape.pos - QPointF(TEXT_INSET, TEXT_INSET)).toPoint())
            self.editing_index = existing
            self.selected = None
        else:
            font = self._text_font()
            edit = TextEditor(self, font, self.color)
            edit.move(pos.x() - TEXT_INSET, pos.y() - edit.height() // 2)
            self.editing_index = None
        edit.committed.connect(self._commit_text)
        edit.cancelled.connect(lambda: self._commit_text(cancel=True))
        edit.show()
        self.releaseKeyboard()
        edit.setFocus()
        edit.grabKeyboard()
        self.text_edit = edit
        self.update()

    def _commit_text(self, cancel=False):
        edit, self.text_edit = self.text_edit, None
        idx, self.editing_index = self.editing_index, None
        if edit is None:
            return
        edit.releaseKeyboard()
        text = edit.toPlainText().rstrip("\n")
        if not cancel:
            pos = QPointF(edit.x() + TEXT_INSET, edit.y() + TEXT_INSET)
            new = list(self.shapes)
            if idx is not None:
                if text.strip():
                    new[idx] = shapes.TextShape(pos, text, edit.color, edit.font())
                else:
                    del new[idx]
                self._commit(new)
            elif text.strip():
                self._commit(new + [shapes.TextShape(pos, text, edit.color, edit.font())])
                self.selected = len(self.shapes) - 1
        edit.deleteLater()
        self.grabKeyboard()
        self.setFocus()
        self.update()

    # --- acciones ---------------------------------------------------------
    def _on_action(self, name):
        {"undo": self._undo, "pin": self._pin, "save": self._save, "ocr": self._ocr,
         "cancel": self._finish, "copy": self._copy}[name]()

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

    def _output(self) -> QPixmap | None:
        if self.text_edit:
            self._commit_text()
        if not self.sel:
            return None
        pm = self.render_selection()
        if not self.fixed:
            self.captured.emit(pm, self.sel.translated(self.virt.topLeft()))
        return pm

    def _copy(self):
        pm = self._output()
        if pm is None:
            return
        self._finish()
        if self.fixed:
            self.editFinished.emit(pm)
        else:
            copy_pixmap(pm)

    def _pin(self):
        if self.fixed:
            return
        pm = self._output()
        if pm is not None:
            pos = self.virt.topLeft() + self.sel.topLeft()
            self._finish()
            self.pinRequested.emit(pm, pos)

    def _save(self):
        if self.fixed:
            return
        pm = self._output()
        if pm is not None:
            self._finish()
            self.saveRequested.emit(pm)

    def _ocr(self):
        # Se usa la imagen anotada: lo tapado con "tapar" no debe aparecer en el texto extraído.
        if self.fixed:
            return
        pm = self._output()
        if pm is not None:
            self._finish()
            self.ocrRequested.emit(pm)

    def _cycle_history(self, step: int):
        """',' recupera la región del recorte anterior; '.' avanza hacia el más reciente."""
        if self.fixed or self.shapes or not self.history_rects:
            return
        i = self.history_index + step
        if 0 <= i < len(self.history_rects):
            self.history_index = i
            self.sel = QRect(self.history_rects[i])
            self._place_toolbar()
            self.update()

    # --- teclado ----------------------------------------------------------
    def keyPressEvent(self, e):
        k = e.key()
        mods = e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if self.text_edit:
            return
        if k == Qt.Key.Key_Escape:
            self._finish()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or (ctrl and k == Qt.Key.Key_C and self.sel):
            self._copy()
        elif ctrl and k == Qt.Key.Key_S:
            self._save()
        elif k == Qt.Key.Key_F3 or (ctrl and k == Qt.Key.Key_T):
            self._pin()
        elif ctrl and (k == Qt.Key.Key_Y or (shift and k == Qt.Key.Key_Z)):
            self._redo()
        elif ctrl and k == Qt.Key.Key_Z:
            self._undo()
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._delete_selected()
        elif k == Qt.Key.Key_Comma:
            self._cycle_history(+1)
        elif k == Qt.Key.Key_Period:
            self._cycle_history(-1)
        elif k == Qt.Key.Key_C and not self.sel:
            color = self.img.pixelColor(self._phys(self.cursor_pos))
            QApplication.clipboard().setText(color.name().upper())
            self._finish()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = 10 if shift else 1
            dx = {Qt.Key.Key_Left: -step, Qt.Key.Key_Right: step}.get(k, 0)
            dy = {Qt.Key.Key_Up: -step, Qt.Key.Key_Down: step}.get(k, 0)
            if self.selected is not None and not self.drag:
                new = list(self.shapes)
                new[self.selected] = new[self.selected].translated(dx, dy)
                self._commit(new)
            elif self.sel and not self.drag and not self.fixed:
                r = self.sel.translated(dx, dy)
                r.moveLeft(max(0, min(r.left(), self.width() - r.width())))
                r.moveTop(max(0, min(r.top(), self.height() - r.height())))
                self.sel = r
                self._place_toolbar()
            elif not self.sel:
                QCursor.setPos(QCursor.pos() + QPoint(dx, dy))
                self.cursor_pos = self.mapFromGlobal(QCursor.pos())
                self._update_hover()
            self.update()
        elif self.sel and not ctrl and k in self.TOOL_KEYS:
            self.toolbar.select_tool(self.TOOL_KEYS[k])
        else:
            super().keyPressEvent(e)

    # --- dibujo -----------------------------------------------------------
    def _phys(self, pos: QPoint) -> QPoint:
        return QPoint(max(0, min(int(pos.x() * self.dpr), self.img.width() - 1)),
                      max(0, min(int(pos.y() * self.dpr), self.img.height() - 1)))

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
            for i, s in enumerate(self.shapes):
                if i != self.editing_index:
                    s.draw(p)
            if self.current:
                self.current.draw(p)
            if self.selected is not None and self.selected < len(self.shapes):
                pen = QPen(ACCENT, 1, Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                p.drawRect(self.shapes[self.selected].bounds())
            p.restore()
            p.setPen(QPen(ACCENT, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.sel.adjusted(0, 0, -1, -1))
            if self.drag not in ("draw", "shape") and not self.fixed:
                p.setBrush(ACCENT)
                p.setPen(QPen(QColor("white"), 1))
                for pt in self._handle_points(self.sel).values():
                    p.drawRect(QRect(pt.x() - 3, pt.y() - 3, 6, 6))
            if not self.fixed:
                self._draw_size_label(p)
        elif self.hover_rect is not None:
            p.setPen(QPen(ACCENT, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.hover_rect.adjusted(1, 1, -2, -2))

        if not self.fixed and (self.sel is None or self.drag in ("new", "resize")):
            self._draw_magnifier(p, self.cursor_pos)

    def _draw_size_label(self, p: QPainter):
        r = self.sel
        text = f"{round(r.width() * self.dpr)} × {round(r.height() * self.dpr)}"
        if self.history_index >= 0:
            text += f"   historial {self.history_index + 1}/{len(self.history_rects)}"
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

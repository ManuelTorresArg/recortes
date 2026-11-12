"""Pruebas de interacción del overlay y de las ventanas fijadas.

Corren con Qt en modo offscreen y una captura sintética: no tocan la pantalla real.
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
"""
import logging
import os
import sys
import types
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv[:1])

from recortes import app as app_module  # noqa: E402
from recortes import shapes  # noqa: E402
from recortes.capture import CaptureOverlay, Screenshot  # noqa: E402
from recortes.pin import PinWindow  # noqa: E402

L = Qt.MouseButton.LeftButton
R = Qt.MouseButton.RightButton
NOMOD = Qt.KeyboardModifier.NoModifier


def synthetic_shot() -> Screenshot:
    """Escritorio de 1000x700 con un patrón de colores (sin negro puro) y dos 'ventanas'."""
    pm = QPixmap(1000, 700)
    pm.fill(QColor(200, 220, 240))
    p = QPainter(pm)
    for i in range(0, 1000, 7):  # franjas irregulares: no coinciden con los bloques del pixelado
        p.fillRect(QRect(i, 0, 3, 700), QColor(30 + i % 200, 120, 60))
    p.end()
    pm.setDevicePixelRatio(1.0)
    return Screenshot(pm, QRect(0, 0, 1000, 700), 1.0, [QRect(0, 0, 1000, 700)],
                      [QRect(100, 100, 300, 200), QRect(50, 50, 600, 500)])


def mouse(w, kind, pos, button=L, buttons=None):
    types_ = {"press": QEvent.Type.MouseButtonPress, "release": QEvent.Type.MouseButtonRelease,
              "move": QEvent.Type.MouseMove, "dbl": QEvent.Type.MouseButtonDblClick}
    if buttons is None:
        buttons = Qt.MouseButton.NoButton if kind in ("release", "move") else button
    b = Qt.MouseButton.NoButton if kind == "move" else button
    pt = QPointF(pos)
    QApplication.sendEvent(w, QMouseEvent(types_[kind], pt, w.mapToGlobal(pt), b, buttons, NOMOD))


def drag(w, a, b, steps=4):
    mouse(w, "press", a)
    for i in range(1, steps + 1):
        mouse(w, "move", a + (b - a) * i / steps, buttons=L)
    mouse(w, "release", b)


class OverlayTest(unittest.TestCase):
    def setUp(self):
        self.o = CaptureOverlay(synthetic_shot())
        self.o.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.finished = []
        self.o.finished.connect(lambda: self.finished.append(True))
        self.o.start()

    def tearDown(self):
        self.o.releaseKeyboard()
        self.o.close()

    def select(self, rect=QRect(200, 150, 400, 300)):
        drag(self.o, rect.topLeft(), rect.topLeft() + QPoint(rect.width(), rect.height()))
        self.assertEqual(self.o.sel, rect)

    # --- selección ---------------------------------------------------------
    def test_drag_creates_selection_and_toolbar(self):
        self.select()
        self.assertTrue(self.o.toolbar.isVisible())

    def test_drag_in_reverse_direction(self):
        drag(self.o, QPoint(600, 450), QPoint(200, 150))
        self.assertEqual(self.o.sel, QRect(200, 150, 400, 300))

    def test_hover_highlights_topmost_window_and_click_selects_it(self):
        mouse(self.o, "move", QPoint(150, 150))
        self.assertEqual(self.o.hover_rect, QRect(100, 100, 300, 200))
        mouse(self.o, "move", QPoint(600, 500))
        self.assertEqual(self.o.hover_rect, QRect(50, 50, 600, 500))
        mouse(self.o, "press", QPoint(600, 500))
        mouse(self.o, "release", QPoint(600, 500))
        self.assertEqual(self.o.sel, QRect(50, 50, 600, 500))

    def test_click_outside_windows_selects_monitor(self):
        mouse(self.o, "move", QPoint(900, 650))
        mouse(self.o, "press", QPoint(900, 650))
        mouse(self.o, "release", QPoint(900, 650))
        self.assertEqual(self.o.sel, QRect(0, 0, 1000, 700))

    def test_resize_with_bottom_right_handle(self):
        self.select()
        drag(self.o, QPoint(600, 450), QPoint(700, 500))
        self.assertEqual(self.o.sel, QRect(200, 150, 500, 350))

    def test_resize_with_left_handle(self):
        self.select()
        drag(self.o, QPoint(200, 300), QPoint(250, 300))
        self.assertEqual(self.o.sel, QRect(250, 150, 350, 300))

    def test_move_selection_by_dragging_inside(self):
        self.select()
        drag(self.o, QPoint(400, 300), QPoint(450, 320))
        self.assertEqual(self.o.sel, QRect(250, 170, 400, 300))

    def test_move_is_clamped_to_screen(self):
        self.select()
        drag(self.o, QPoint(400, 300), QPoint(2000, 2000))
        self.assertEqual(self.o.sel, QRect(600, 400, 400, 300))

    def test_arrow_keys_move_selection(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_Right)
        QTest.keyClick(self.o, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.o.sel.topLeft(), QPoint(201, 160))

    def test_right_click_resets_then_closes(self):
        self.select()
        mouse(self.o, "press", QPoint(300, 300), button=R)
        self.assertIsNone(self.o.sel)
        self.assertFalse(self.finished)
        mouse(self.o, "press", QPoint(300, 300), button=R)
        self.assertTrue(self.finished)

    def test_escape_closes(self):
        QTest.keyClick(self.o, Qt.Key.Key_Escape)
        self.assertTrue(self.finished)

    # --- anotaciones ---------------------------------------------------------
    def test_draw_rect_and_undo(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_R)
        self.assertEqual(self.o.tool, "rect")
        self.assertTrue(self.o.toolbar.tool_buttons["rect"].isChecked())
        drag(self.o, QPoint(250, 200), QPoint(350, 280))
        self.assertEqual(len(self.o.shapes), 1)
        self.assertIsInstance(self.o.shapes[0], shapes.RectShape)
        self.assertEqual(self.o.sel, QRect(200, 150, 400, 300), "dibujar no debe mover la selección")
        QTest.keyClick(self.o, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.o.shapes, [])

    def test_toolbar_button_toggles_tool(self):
        self.select()
        btn = self.o.toolbar.tool_buttons["arrow"]
        btn.click()
        self.assertEqual(self.o.tool, "arrow")
        btn.click()
        self.assertIsNone(self.o.tool)

    def test_all_tools_draw_without_errors(self):
        self.select()
        tools = ("rect", "ellipse", "arrow", "pen", "marker", "mosaic", "redact")
        for i, key in enumerate(tools):  # posiciones distintas: un clic sobre la forma seleccionada la mueve
            self.o.toolbar.select_tool(key)
            drag(self.o, QPoint(210 + i * 50, 160), QPoint(250 + i * 50, 200))
        self.assertEqual(len(self.o.shapes), 7)
        self.o.grab()  # fuerza un paintEvent completo
        self.o.render_selection()

    def test_text_tool(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_T)
        mouse(self.o, "press", QPoint(300, 300))
        self.assertIsNotNone(self.o.text_edit)
        QTest.keyClicks(self.o.text_edit, "Hola")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return)
        self.assertIsNone(self.o.text_edit)
        self.assertEqual(self.o.shapes[-1].text, "Hola")
        self.assertFalse(self.finished, "Enter dentro del texto no debe copiar ni cerrar")

    def test_text_escape_cancels_only_the_text(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_T)
        mouse(self.o, "press", QPoint(300, 300))
        QTest.keyClicks(self.o.text_edit, "x")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Escape)
        self.assertIsNone(self.o.text_edit)
        self.assertEqual(self.o.shapes, [])
        self.assertFalse(self.finished)

    def test_redact_is_fully_opaque_in_export(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_B)
        drag(self.o, QPoint(250, 200), QPoint(350, 260))
        img = self.o.render_selection().toImage()
        for x in range(50, 150):
            for y in range(50, 110):
                self.assertEqual(img.pixelColor(x, y).rgb(), QColor(0, 0, 0).rgb(), (x, y))
        self.assertNotEqual(img.pixelColor(10, 10).rgb(), QColor(0, 0, 0).rgb())

    def test_mosaic_changes_pixels(self):
        self.select()
        before = self.o.render_selection().toImage()
        QTest.keyClick(self.o, Qt.Key.Key_X)
        drag(self.o, QPoint(250, 200), QPoint(350, 260))
        after = self.o.render_selection().toImage()
        self.assertNotEqual(before, after)

    # --- salida -----------------------------------------------------------------
    def test_enter_copies_to_clipboard_and_closes(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_Return)
        self.assertTrue(self.finished)
        img = QApplication.clipboard().image()
        self.assertEqual((img.width(), img.height()), (400, 300))

    def test_double_click_copies(self):
        self.select()
        mouse(self.o, "dbl", QPoint(400, 300))
        self.assertTrue(self.finished)

    def test_pin_emits_global_position(self):
        got = []
        self.o.pinRequested.connect(lambda pm, pos: got.append((pm.size(), pos)))
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_F3)
        self.assertEqual(got[0][1], QPoint(200, 150))
        self.assertEqual((got[0][0].width(), got[0][0].height()), (400, 300))

    def test_save_emits_pixmap(self):
        got = []
        self.o.saveRequested.connect(got.append)
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(got), 1)
        self.assertTrue(self.finished)

    def test_c_copies_pixel_color(self):
        mouse(self.o, "move", QPoint(905, 300))
        QTest.keyClick(self.o, Qt.Key.Key_C)
        expected = self.o.img.pixelColor(905, 300).name().upper()
        self.assertEqual(QApplication.clipboard().text(), expected)
        self.assertTrue(self.finished)


class PinTest(unittest.TestCase):
    def setUp(self):
        pm = QPixmap(200, 100)
        pm.fill(QColor("red"))
        self.w = PinWindow(pm, QPoint(100, 100))
        self.w.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.w.show()

    def tearDown(self):
        self.w.close()

    def wheel(self, delta, mods=NOMOD):
        pos = QPointF(100, 50)
        ev = QWheelEvent(pos, self.w.mapToGlobal(pos), QPoint(), QPoint(0, delta),
                         Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(self.w, ev)

    def test_wheel_zoom_and_reset(self):
        self.wheel(120)
        self.assertAlmostEqual(self.w.scale, 1.1)
        self.assertEqual(self.w.size().width(), 220)
        QTest.keyClick(self.w, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.w.size().width(), 200)

    def test_ctrl_wheel_opacity(self):
        self.wheel(-240, Qt.KeyboardModifier.ControlModifier)
        self.assertAlmostEqual(self.w.windowOpacity(), 0.8, places=2)

    def test_escape_closes_and_signals(self):
        closed = []
        self.w.closed.connect(closed.append)
        QTest.keyClick(self.w, Qt.Key.Key_Escape)
        self.assertEqual(closed, [self.w])


class ExceptHookTest(unittest.TestCase):
    def test_hook_logs_and_releases_overlay(self):
        overlay = CaptureOverlay(synthetic_shot())
        overlay.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        overlay.start()
        messages = []
        tray = types.SimpleNamespace(showMessage=lambda *a: messages.append(a))
        controller = types.SimpleNamespace(overlay=overlay, tray=tray)
        old = sys.excepthook
        try:
            app_module.install_excepthook(controller)
            with self.assertLogs("recortes", logging.ERROR) as cm:
                try:
                    raise RuntimeError("falla de prueba")
                except RuntimeError:
                    sys.excepthook(*sys.exc_info())
        finally:
            sys.excepthook = old
        self.assertIn("falla de prueba", cm.output[0])
        self.assertIsNone(controller.overlay)
        self.assertFalse(overlay.isVisible())
        self.assertEqual(len(messages), 1)


if __name__ == "__main__":
    unittest.main()

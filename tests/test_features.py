"""Pruebas de: edición de anotaciones, numeración, texto multilínea, historial, OCR,
anotar recortes fijados, configuración y atajos. Offscreen; no tocan la configuración real.
"""
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_interaction import L, R, drag, mouse, synthetic_shot  # noqa: E402

from PySide6.QtCore import QEventLoop, QPoint, QPointF, QRect, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from recortes import app as app_module  # noqa: E402
from recortes import config as config_module  # noqa: E402
from recortes import keybindings, ocr, shapes  # noqa: E402
from recortes.capture import CaptureOverlay  # noqa: E402
from recortes.config import Config  # noqa: E402
from recortes.history import History  # noqa: E402
from recortes.pin import PinWindow  # noqa: E402

BLACK = QColor(0, 0, 0).rgb()


def temp_config(tmp: Path) -> Config:
    return Config(QSettings(str(tmp / "recortes.conf"), QSettings.Format.IniFormat))


def wait_for(signal_owner_signal, timeout=5000):
    loop = QEventLoop()
    got = []
    signal_owner_signal.connect(lambda *a: (got.append(a), loop.quit()))
    QTimer.singleShot(timeout, loop.quit)
    loop.exec()
    return got


class OverlayBase(unittest.TestCase):
    fixed = None
    history_rects = None

    def setUp(self):
        self.o = CaptureOverlay(synthetic_shot(), history_rects=self.history_rects, fixed=self.fixed)
        self.o.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.finished = []
        self.o.finished.connect(lambda: self.finished.append(True))
        self.o.start()

    def tearDown(self):
        self.o.releaseKeyboard()
        self.o.close()

    def select(self, rect=QRect(200, 150, 400, 300)):
        drag(self.o, rect.topLeft(), rect.topLeft() + QPoint(rect.width(), rect.height()))

    def draw_rect(self, a=QPoint(250, 200), b=QPoint(350, 280)):
        self.o.toolbar.select_tool("rect")
        drag(self.o, a, b)
        return self.o.shapes[-1]


class EditShapesTest(OverlayBase):
    def test_new_shape_is_selected(self):
        self.select()
        self.draw_rect()
        self.assertEqual(self.o.selected, 0)

    def test_drag_shape_without_tool_moves_it_and_undo_restores(self):
        self.select()
        original = self.draw_rect()
        self.o.toolbar.select_tool(None)
        self.o.selected = None
        drag(self.o, QPoint(250, 240), QPoint(280, 260))  # sobre el borde izquierdo
        moved = self.o.shapes[0]
        self.assertEqual((moved.p1, moved.p2), (QPointF(280, 220), QPointF(380, 300)))
        self.assertEqual(self.o.sel, QRect(200, 150, 400, 300), "mover la forma no mueve la selección")
        QTest.keyClick(self.o, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertIs(self.o.shapes[0], original)
        QTest.keyClick(self.o, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.o.shapes[0].p1, QPointF(280, 220))

    def test_click_inside_empty_area_still_moves_selection(self):
        self.select()
        self.draw_rect()
        self.o.toolbar.select_tool(None)
        drag(self.o, QPoint(500, 400), QPoint(510, 410))
        self.assertEqual(self.o.sel, QRect(210, 160, 400, 300))

    def test_with_tool_dragging_selected_shape_moves_it(self):
        self.select()
        self.draw_rect()
        drag(self.o, QPoint(250, 240), QPoint(260, 240))
        self.assertEqual(len(self.o.shapes), 1)
        self.assertEqual(self.o.shapes[0].p1, QPointF(260, 200))

    def test_delete_selected_shape(self):
        self.select()
        self.draw_rect()
        QTest.keyClick(self.o, Qt.Key.Key_Delete)
        self.assertEqual(self.o.shapes, [])
        self.assertIsNone(self.o.selected)
        QTest.keyClick(self.o, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(self.o.shapes), 1)

    def test_recolor_and_resize_selected_shape(self):
        self.select()
        self.draw_rect()
        self.o.toolbar.color_buttons[3].click()   # azul
        self.o.toolbar.width_buttons[7].click()
        s = self.o.shapes[0]
        self.assertEqual(s.color.name(), "#0a84ff")
        self.assertEqual(s.width, 7)
        self.assertEqual(len(self.o.undo_stack), 3)

    def test_redact_is_never_recolored(self):
        self.select()
        self.o.toolbar.select_tool("redact")
        drag(self.o, QPoint(250, 200), QPoint(300, 250))
        self.o.toolbar.color_buttons[4].click()   # blanco
        self.assertEqual(self.o.shapes[0].color.rgb(), BLACK)

    def test_arrow_keys_move_selected_shape(self):
        self.select()
        self.draw_rect()
        QTest.keyClick(self.o, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.o.shapes[0].p1, QPointF(260, 200))
        self.assertEqual(self.o.sel, QRect(200, 150, 400, 300))

    def test_empty_click_with_tool_adds_nothing(self):
        self.select()
        self.o.toolbar.select_tool("rect")
        mouse(self.o, "press", QPoint(300, 300))
        mouse(self.o, "release", QPoint(300, 300))
        self.assertEqual(self.o.shapes, [])


class StepAndTextTest(OverlayBase):
    def test_step_numbering(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_N)
        for x in (250, 320, 390):
            mouse(self.o, "press", QPoint(x, 300))
            mouse(self.o, "release", QPoint(x, 300))
        self.assertEqual([s.number for s in self.o.shapes], [1, 2, 3])
        QTest.keyClick(self.o, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        mouse(self.o, "press", QPoint(460, 300))
        mouse(self.o, "release", QPoint(460, 300))
        self.assertEqual([s.number for s in self.o.shapes], [1, 2, 3])
        self.o.render_selection()

    def test_multiline_text(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_T)
        mouse(self.o, "press", QPoint(300, 300))
        QTest.keyClicks(self.o.text_edit, "uno")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClicks(self.o.text_edit, "dos")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return)
        self.assertEqual(self.o.shapes[-1].text, "uno\ndos")
        self.assertFalse(self.finished)
        r = self.o.shapes[-1].text_rect()
        self.assertGreater(r.height(), 1.8 * self.o.shapes[-1].font.pixelSize())

    def _add_text(self, text="hola", at=QPoint(300, 300)):
        QTest.keyClick(self.o, Qt.Key.Key_T)
        mouse(self.o, "press", at)
        QTest.keyClicks(self.o.text_edit, text)
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return)
        return self.o.shapes[-1]

    def test_double_click_edits_existing_text(self):
        self.select()
        t = self._add_text()
        self.o.toolbar.select_tool(None)
        center = t.text_rect().center().toPoint()
        mouse(self.o, "dbl", center)
        self.assertIsNotNone(self.o.text_edit)
        self.assertEqual(self.o.text_edit.toPlainText(), "hola")
        QTest.keyClicks(self.o.text_edit, " mundo")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return)
        self.assertEqual(len(self.o.shapes), 1)
        self.assertEqual(self.o.shapes[0].text, "hola mundo")
        self.assertEqual(self.o.shapes[0].pos, t.pos, "editar no debe desplazar el texto")
        self.assertFalse(self.finished, "doble clic sobre texto no debe copiar")
        QTest.keyClick(self.o, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.o.shapes[0].text, "hola")

    def test_text_tool_click_on_text_edits_it(self):
        self.select()
        t = self._add_text()
        mouse(self.o, "press", t.text_rect().center().toPoint())
        self.assertEqual(self.o.text_edit.toPlainText(), "hola")
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Escape)
        self.assertEqual(self.o.shapes[0].text, "hola", "Esc al editar conserva el original")

    def test_erasing_text_removes_shape(self):
        self.select()
        t = self._add_text("x")
        mouse(self.o, "press", t.text_rect().center().toPoint())
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Backspace)
        QTest.keyClick(self.o.text_edit, Qt.Key.Key_Return)
        self.assertEqual(self.o.shapes, [])

    def test_copy_while_editing_commits_text_first(self):
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_T)
        mouse(self.o, "press", QPoint(300, 300))
        QTest.keyClicks(self.o.text_edit, "pendiente")
        self.o.toolbar.action_buttons["copy"].click()
        self.assertTrue(self.finished)
        self.assertEqual(self.o.shapes[-1].text, "pendiente")


class OverlayHistoryTest(OverlayBase):
    history_rects = [QRect(10, 10, 100, 80), QRect(300, 300, 200, 100)]  # más reciente primero

    def test_comma_and_period_cycle_previous_regions(self):
        QTest.keyClick(self.o, Qt.Key.Key_Comma)
        self.assertEqual(self.o.sel, QRect(10, 10, 100, 80))
        QTest.keyClick(self.o, Qt.Key.Key_Comma)
        self.assertEqual(self.o.sel, QRect(300, 300, 200, 100))
        QTest.keyClick(self.o, Qt.Key.Key_Comma)  # no hay más
        self.assertEqual(self.o.sel, QRect(300, 300, 200, 100))
        QTest.keyClick(self.o, Qt.Key.Key_Period)
        self.assertEqual(self.o.sel, QRect(10, 10, 100, 80))

    def test_history_does_not_discard_annotations(self):
        self.select()
        self.draw_rect()
        QTest.keyClick(self.o, Qt.Key.Key_Comma)
        self.assertEqual(self.o.sel, QRect(200, 150, 400, 300))

    def test_outputs_emit_captured_with_global_rect(self):
        got = []
        self.o.captured.connect(lambda pm, r: got.append(r))
        self.select()
        QTest.keyClick(self.o, Qt.Key.Key_Return)
        self.assertEqual(got, [QRect(200, 150, 400, 300)])


class FixedModeTest(OverlayBase):
    fixed = QRect(300, 200, 200, 150)

    def test_selection_is_locked(self):
        self.assertEqual(self.o.sel, self.fixed)
        drag(self.o, QPoint(50, 50), QPoint(150, 150))       # fuera
        drag(self.o, QPoint(500, 350), QPoint(600, 450))     # asa inferior derecha
        drag(self.o, QPoint(400, 280), QPoint(450, 300))     # adentro sin herramienta
        QTest.keyClick(self.o, Qt.Key.Key_Left)
        self.assertEqual(self.o.sel, self.fixed)

    def test_toolbar_has_no_pin_save_ocr(self):
        self.assertEqual(set(self.o.toolbar.action_buttons), {"undo", "cancel", "copy"})
        self.assertTrue(self.o.toolbar.isVisible())

    def test_enter_emits_edit_without_touching_clipboard(self):
        QApplication.clipboard().setText("sin cambios")
        got = []
        self.o.editFinished.connect(got.append)
        self.o.toolbar.select_tool("redact")
        drag(self.o, QPoint(310, 210), QPoint(350, 250))
        QTest.keyClick(self.o, Qt.Key.Key_Return)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].toImage().pixelColor(20, 20).rgb(), BLACK)
        self.assertEqual(QApplication.clipboard().text(), "sin cambios")

    def test_right_click_cancels(self):
        got = []
        self.o.editFinished.connect(got.append)
        mouse(self.o, "press", QPoint(400, 300), button=R)
        self.assertTrue(self.finished)
        self.assertEqual(got, [])


class HistoryStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = temp_config(self.dir)
        self.h = History(self.cfg, self.dir / "history")
        self.pm = QPixmap(30, 20)
        self.pm.fill(QColor("red"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_list_prune_and_permissions(self):
        self.cfg.set("history_max", 2)
        for i in range(3):
            self.h.add(self.pm, QRect(i, i, 30, 20))
        entries = self.h.entries()
        self.assertEqual([e["rect"].x() for e in entries], [2, 1])
        self.assertEqual(len(list((self.dir / "history").glob("*.png"))), 2)
        self.assertEqual(stat.S_IMODE((self.dir / "history").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(entries[0]["path"]).stat().st_mode), 0o600)

    def test_disabled_stores_nothing(self):
        self.cfg.set("history_enabled", False)
        self.h.add(self.pm, QRect(0, 0, 30, 20))
        self.assertEqual(self.h.entries(), [])

    def test_clear(self):
        self.h.add(self.pm, QRect(0, 0, 30, 20))
        self.h.clear()
        self.assertEqual(self.h.entries(), [])
        self.assertEqual(list((self.dir / "history").glob("*.png")), [])

    def test_corrupt_index_is_ignored(self):
        (self.dir / "history").mkdir()
        (self.dir / "history" / "index.json").write_text("{no es json")
        self.assertEqual(self.h.entries(), [])
        self.h.add(self.pm, QRect(0, 0, 30, 20))
        self.assertEqual(len(self.h.entries()), 1)


FAKE_TESSERACT = textwrap.dedent("""\
    #!/bin/sh
    if [ "$1" = "--list-langs" ]; then
      printf 'List of available languages (2):\\neng\\nspa\\n'; exit 0
    fi
    [ -f "$1" ] || { echo "no input" >&2; exit 1; }
    echo "$@" > "$(dirname "$0")/args.txt"
    printf '\\n  Hola mundo  \\nsegunda línea\\n\\f'
""")


class OcrTest(unittest.TestCase):
    def setUp(self):
        ocr.available_langs.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name)
        self.pm = QPixmap(100, 40)
        self.pm.fill(QColor("white"))

    def tearDown(self):
        ocr.available_langs.cache_clear()
        self.tmp.cleanup()

    def fake_path(self):
        exe = self.bin / "tesseract"
        exe.write_text(FAKE_TESSERACT)
        exe.chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})

    def test_clean_text(self):
        self.assertEqual(ocr.clean_text("\n\n a  \nb \f\n\n"), " a\nb")

    def test_resolve_langs(self):
        with mock.patch.object(ocr, "available_langs", return_value=("eng", "spa")):
            self.assertEqual(ocr.resolve_langs("spa+eng+fra"), "spa+eng")
            self.assertEqual(ocr.resolve_langs("fra"), "eng")
        with mock.patch.object(ocr, "available_langs", return_value=()):
            self.assertIsNone(ocr.resolve_langs("spa"))

    def test_missing_tesseract_reports_install_hint(self):
        with mock.patch.object(ocr, "tesseract_path", return_value=None):
            job = ocr.OcrJob(self.pm, "spa")
            got = []
            job.failed.connect(got.append)
            job.start()
        self.assertIn("apt install tesseract-ocr", got[0])

    def test_runs_tesseract_and_cleans_temp_file(self):
        with self.fake_path():
            job = ocr.OcrJob(self.pm, "spa+eng")
            job.start()
            tmp_file = job.tmp
            got = wait_for(job.finished)
        self.assertEqual(got[0][0], "  Hola mundo\nsegunda línea")
        self.assertFalse(Path(tmp_file).exists(), "el PNG temporal debe borrarse")
        args = (self.bin / "args.txt").read_text()
        self.assertIn("-l spa+eng", args)

    def test_overlay_ocr_uses_annotated_image(self):
        o = CaptureOverlay(synthetic_shot())
        o.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        got = []
        o.ocrRequested.connect(got.append)
        o.start()
        drag(o, QPoint(200, 150), QPoint(600, 450))
        o.toolbar.select_tool("redact")
        drag(o, QPoint(210, 160), QPoint(300, 200))
        o.toolbar.action_buttons["ocr"].click()
        o.close()
        self.assertEqual(got[0].toImage().pixelColor(30, 20).rgb(), BLACK)


class PinTest(unittest.TestCase):
    def test_set_pixmap_resets_zoom_and_space_requests_annotation(self):
        pm = QPixmap(200, 100)
        pm.fill(QColor("red"))
        w = PinWindow(pm, QPoint(10, 10))
        w.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        w.show()
        w.set_scale(2.0)
        new = QPixmap(50, 40)
        w.set_pixmap(new)
        self.assertEqual((w.scale, w.width(), w.height()), (1.0, 50, 40))
        got = []
        w.annotateRequested.connect(got.append)
        QTest.keyClick(w, Qt.Key.Key_Space)
        self.assertEqual(got, [w])
        w.close()


class ControllerAnnotateTest(unittest.TestCase):
    """Flujo completo: fijar → anotar → aplicar, con la captura reemplazada por una sintética."""

    def test_annotate_pin_end_to_end(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(app_module, "SERVER_NAME", f"recortes-test-{os.getpid()}"), \
                mock.patch.object(app_module, "grab_desktop", synthetic_shot), \
                mock.patch.object(app_module, "Config", lambda: temp_config(Path(tmp.name))):
            c = app_module.Recortes(QApplication.instance())
            c.history = History(c.config, Path(tmp.name) / "h")
            pm = QPixmap(120, 80)
            pm.fill(QColor("white"))
            pin = c.pin(pm, QPoint(300, 200))
            c.annotate_pin(pin)
            QTest.qWait(300)
            ov = c.overlay
            self.assertIsNotNone(ov)
            self.assertTrue(ov.fixed)
            self.assertFalse(pin.isVisible())
            ov.toolbar.select_tool("redact")
            drag(ov, QPoint(300, 200), QPoint(340, 240))
            QTest.keyClick(ov, Qt.Key.Key_Return)
            self.assertIsNone(c.overlay)
            self.assertTrue(pin.isVisible())
            img = pin.pixmap.toImage()
            self.assertEqual(img.pixelColor(10, 10).rgb(), BLACK)
            self.assertEqual(img.pixelColor(100, 70).rgb(), QColor("white").rgb())
            self.assertEqual(c.history.entries(), [], "anotar un fijado no agrega al historial")
            c.shutdown()


class SettingsTest(unittest.TestCase):
    def test_to_gsettings(self):
        self.assertEqual(keybindings.to_gsettings("F1"), "F1")
        self.assertEqual(keybindings.to_gsettings("Ctrl+Shift+A"), "<Primary><Shift>a")
        self.assertEqual(keybindings.to_gsettings("Meta+Print"), "<Super>Print")
        self.assertEqual(keybindings.to_gsettings("Alt+Space"), "<Alt>space")
        self.assertEqual(keybindings.to_gsettings("<Primary>q"), "<Primary>q")

    def test_dialog_saves_config_without_touching_desktop(self):
        from recortes import settings_dialog
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        autostart = Path(tmp.name) / "autostart" / "recortes.desktop"
        cfg = temp_config(Path(tmp.name))
        with mock.patch.object(settings_dialog.keybindings, "is_cinnamon", return_value=False), \
                mock.patch.object(settings_dialog.keybindings, "install") as install, \
                mock.patch.object(config_module, "AUTOSTART_FILE", autostart):
            d = settings_dialog.SettingsDialog(cfg)
            d.format.setCurrentIndex(1)
            d.history_enabled.setChecked(False)
            d.history_max.setValue(5)
            d.ocr_langs.setText("eng")
            d.save_dir.setText(tmp.name)
            d.autostart.setChecked(True)
            d.accept()
            install.assert_not_called()
            self.assertTrue(autostart.exists())
            self.assertIn("Exec=", autostart.read_text())
        self.assertEqual(cfg.get("format"), "jpg")
        self.assertFalse(cfg.get("history_enabled"))
        self.assertEqual(cfg.get("history_max"), 5)
        self.assertEqual(cfg.get("ocr_langs"), "eng")
        self.assertEqual(cfg.save_dir(), Path(tmp.name))

    def test_dialog_registers_changed_shortcuts_on_cinnamon(self):
        from recortes import settings_dialog
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = temp_config(Path(tmp.name))
        with mock.patch.object(settings_dialog.keybindings, "is_cinnamon", return_value=True), \
                mock.patch.object(settings_dialog.keybindings, "install") as install, \
                mock.patch.object(config_module, "AUTOSTART_FILE", Path(tmp.name) / "a.desktop"):
            d = settings_dialog.SettingsDialog(cfg)
            from PySide6.QtGui import QKeySequence
            d.capture_key.setKeySequence(QKeySequence("Ctrl+Shift+A"))
            d.accept()
        install.assert_called_once()
        self.assertEqual(install.call_args.args[1:], ("Ctrl+Shift+A", "F3"))
        self.assertEqual(cfg.get("capture_key"), "Ctrl+Shift+A")


if __name__ == "__main__":
    unittest.main()

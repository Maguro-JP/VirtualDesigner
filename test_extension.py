"""AtelIer 拡張の試験。拡張の形、ダイアログの各タブで作れること、本体の置き場読み込みで登録できること"""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "atelier_extension"))

try:
    from PySide6.QtWidgets import QApplication, QMainWindow
    HAS_QT = True
except ImportError:
    HAS_QT = False

CORE_FILES = ("vd_common.py", "avatar_core.py", "item_core.py", "space_core.py")


def _app():
    return QApplication.instance() or QApplication([])


def _ink(svg, color, box=None, side=400):
    """SVG を Qt で描き、color に近い画素の範囲（左, 上, 右, 下。割合）を返す"""
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    img = QImage(side, side, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    QSvgRenderer(svg.encode("utf-8")).render(p)
    p.end()
    want = QColor(color)
    x0, y0, x1, y1 = [round(v * side) for v in (box or (0, 0, 1, 1))]
    hit = [(x, y) for y in range(y0, y1) for x in range(x0, x1)
           for c in (img.pixelColor(x, y),) if c.alpha() > 200 and
           max(abs(c.red() - want.red()), abs(c.green() - want.green()), abs(c.blue() - want.blue())) < 40]
    xs, ys = [x / side for x, _ in hit], [y / side for _, y in hit]
    return min(xs), min(ys), max(xs), max(ys)


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class ExtensionShapeTest(unittest.TestCase):
    def test_manifest_and_object(self):
        spec = json.loads((ROOT / "atelier_extension" / "extension.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["module"], "virtual_designer.extension")
        self.assertEqual(spec["attr"], "EXTENSION")
        from virtual_designer.extension import EXTENSION
        self.assertEqual(EXTENSION.name, "virtual-designer")
        self.assertTrue(callable(EXTENSION.attach))

    def test_attach_adds_menu(self):
        _app()
        from virtual_designer.extension import EXTENSION
        win = QMainWindow()
        EXTENSION.attach(win)
        titles = [a.text() for a in win.menuBar().actions()]
        self.assertIn("バーチャルデザイン", titles)


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class DialogTest(unittest.TestCase):
    def setUp(self):
        _app()
        from virtual_designer.extension import VirtualDesignerDialog
        self.dlg = VirtualDesignerDialog()

    def test_has_three_tabs(self):
        self.assertEqual(self.dlg.tabs.count(), 3)
        labels = [self.dlg.tabs.tabText(i) for i in range(3)]
        self.assertEqual(labels, ["アバター", "空間", "道具"])

    def test_each_tab_builds_svg(self):
        for tab in (self.dlg.avatar_tab, self.dlg.space_tab, self.dlg.item_tab):
            with self.subTest(tab=type(tab).__name__):
                svg = tab.current_svg()
                self.assertIn("<svg", svg)
                self.assertNotIn("<script", svg)

    def test_avatar_tab_options_change_svg(self):
        tab = self.dlg.avatar_tab
        base = tab.current_svg()
        tab.hair_style.setCurrentIndex(tab.hair_style.findData("twintails"))
        self.assertNotEqual(tab.current_svg(), base)

    def test_item_tab_options_change_svg(self):
        tab = self.dlg.item_tab
        base = tab.current_svg()
        tab.item.setCurrentIndex(tab.item.findData("sword"))
        self.assertNotEqual(tab.current_svg(), base)

    def test_space_tab_placements(self):
        tab = self.dlg.space_tab
        self.assertGreaterEqual(len(tab.placements), 1)
        before = tab.current_svg()
        tab._add()
        self.assertNotEqual(tab.current_svg(), before)
        tab._remove()
        self.assertEqual(tab.current_svg(), before)

    def test_invalid_color_is_an_error(self):
        tab = self.dlg.avatar_tab
        tab.skin.setText("red")
        # core は拡張がファイルの場所から読むため、例外のクラスは import した物と別物になる。ValueError として見る
        with self.assertRaises(ValueError):
            tab.current_svg()
        self.assertNotEqual(tab.status.text(), "")

    def test_long_name_stays_on_its_plate(self):
        """30 文字までの名前が、札からも絵の端からも出ない。字の高さは札の真ん中"""
        for tab, middle in ((self.dlg.avatar_tab, 469 / 512), (self.dlg.item_tab, 469 / 512), (self.dlg.space_tab, 28 / 384)):
            for name in ("W" * 30, "H"):
                with self.subTest(tab=type(tab).__name__, name=name):
                    tab.name.setText(name)
                    svg = tab.current_svg()
                    plain = svg.replace('fill="#ffffff">' + name, 'fill="#ff0000">' + name) \
                               .replace('fill="#5a4632">' + name, 'fill="#ff0000">' + name)
                    left, top, right, bottom = _ink(plain, "#ff0000", side=512)
                    self.assertGreater(left, 16 / 512)
                    self.assertLess(right, 496 / 512)
                    self.assertAlmostEqual((top + bottom) / 2, middle, delta=0.012)

    def test_enter_in_a_field_presses_no_button(self):
        """欄で Enter を押しただけで、置いて閉じたり保存の窓が開いたりしない"""
        app = _app()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QFileDialog
        from unittest import mock
        self.dlg.show()
        self.dlg.avatar_tab.name.setFocus()
        app.processEvents()
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as asked:
            QTest.keyClick(self.dlg.avatar_tab.name, Qt.Key_Return)
        asked.assert_not_called()

    def test_long_reason_does_not_widen_the_window(self):
        app = _app()
        self.dlg.show()
        app.processEvents()
        width = self.dlg.sizeHint().width()
        self.dlg.avatar_tab.skin.setText("長い値" * 60)
        self.assertLessEqual(self.dlg.sizeHint().width(), width)

    @unittest.skipUnless(sys.platform.startswith("linux"), "書ける大きさの上限で空きの無いディスクの代わりにする")
    def test_failed_save_keeps_the_old_file_and_warns(self):
        import resource
        from unittest import mock
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        limit = resource.getrlimit(resource.RLIMIT_FSIZE)
        for kind in ("svg", "png"):
            with self.subTest(kind=kind), TemporaryDirectory() as d:
                target = Path(d) / f"前の絵.{kind}"
                target.write_bytes(b"previous")
                with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")), \
                        mock.patch.object(QMessageBox, "warning") as warned:
                    resource.setrlimit(resource.RLIMIT_FSIZE, (64, limit[1]))
                    try:
                        getattr(self.dlg.avatar_tab, f"_save_{kind}")()
                    finally:
                        resource.setrlimit(resource.RLIMIT_FSIZE, limit)
                    warned.assert_called_once()
                    self.assertEqual(target.read_bytes(), b"previous")
                    getattr(self.dlg.avatar_tab, f"_save_{kind}")()   # 書けるときは替わり、保存できたことが出る
                    warned.assert_called_once()
                self.assertNotEqual(target.read_bytes(), b"previous")
                self.assertIn("保存しました", self.dlg.avatar_tab.status.text())


class DropInLoadTest(unittest.TestCase):
    """本体（AtelIer）の load_dropins で、インストールした形のフォルダが登録できること"""

    def test_loads_through_atelier(self):
        atelier_home = os.environ.get("ATELIER_HOME", str(ROOT.parent / "AtelIer-work"))
        if not (Path(atelier_home) / "atelier" / "extensions.py").is_file():
            self.skipTest("AtelIer のソースが近くに無い")
        sys.path.insert(0, atelier_home)
        from atelier import extensions
        with TemporaryDirectory() as d:
            dst = Path(d) / "VirtualDesigner"
            shutil.copytree(ROOT / "atelier_extension", dst)
            for name in CORE_FILES:
                shutil.copy2(ROOT / name, dst / name)
            names = extensions.load_dropins(Path(d))
            self.assertIn("virtual-designer", names)
            self.assertIn("virtual-designer", [e.name for e in extensions.registered()])


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class PlaceOnCanvasTest(unittest.TestCase):
    def press(self, widget):
        from PySide6.QtWidgets import QPushButton
        next(b for b in widget.findChildren(QPushButton) if b.text() == "キャンバスに置く").click()

    def test_the_picture_goes_to_the_canvas(self):
        """置く口（place_svg）のある AtelIer では、作った絵がそのまま届いて窓が閉じる。口の無い前の版では、押せない物を出さない"""
        _app()
        from virtual_designer.extension import VirtualDesignerDialog

        class Window(QMainWindow):
            got = []

            def place_svg(self, svg, name):
                self.got.append((svg, name))
                return True
        win = Window()
        dlg = VirtualDesignerDialog(win)
        self.assertLess(dlg.sizeHint().height(), 900)   # よくある画面の高さで、ボタンが外へ出ない
        for i in range(dlg.tabs.count()):
            tab = dlg.tabs.widget(i)
            self.press(tab)
            self.assertEqual(win.got.pop(), (tab.current_svg(), dlg.tabs.tabText(i)))
        self.assertEqual(dlg.result(), VirtualDesignerDialog.Accepted)
        old = QMainWindow()
        with self.assertRaises(StopIteration):
            self.press(VirtualDesignerDialog(old))


if __name__ == "__main__":
    unittest.main()

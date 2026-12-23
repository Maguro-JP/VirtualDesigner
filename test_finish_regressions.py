"""完成作業（2026-12-06）の回帰テスト。

対象: 日次バグレポートの未解消指摘
- B1 背景色の既定値が DEFAULTS と食い違う
- B2 SVG 保存フォールバックが 400 を握り潰す
- B6 HEAD に本文が付く
- S2 JS num() の丸めが Python と食い違う
- 拡張 B1/B2/B3/S3 保存・ロード・attach の無通知/無確認
- Z2 VERSION が無く版が照合できない
"""
import http.client
import json
import re
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import avatar_core
import item_core
import server

ROOT = Path(__file__).resolve().parent


class TestBackgroundDefaults(unittest.TestCase):
    def test_avatar_empty_spec_uses_defaults_background(self):
        spec = avatar_core.validate_spec({})
        self.assertEqual(spec["background"], avatar_core.DEFAULTS["background"])
        self.assertEqual(spec["background2"], avatar_core.DEFAULTS["background2"])

    def test_item_empty_spec_uses_defaults_background(self):
        spec = item_core.validate_spec({})
        self.assertEqual(spec["background"], item_core.DEFAULTS["background"])
        self.assertEqual(spec["background2"], item_core.DEFAULTS["background2"])


class TestHeadNoBody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()

    def test_head_not_served_path_has_no_body(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("HEAD", "/server.py")
        res = conn.getresponse(); body = res.read(); conn.close()
        self.assertEqual(res.status, 404)
        self.assertEqual(body, b"")


class TestIndexHtml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_save_fallback_does_not_swallow_400(self):
        seg = self.html[self.html.index("async function saveSvgViaServer"):]
        seg = seg[:seg.index("\n}\n") + 3]
        self.assertIn("res.ok", seg)
        # 400 等の応答エラーは接続失敗と区別し、ローカル保存しない旨が分かる分岐
        self.assertIn("サーバーが仕様を拒否しました", seg)

    def test_num_uses_half_even(self):
        seg = self.html[self.html.index("function num(v)"):]
        seg = seg[:seg.index("\n}\n") + 3]
        self.assertIn("roundHalfEven", seg)

    def test_loaded_json_is_validated_before_apply(self):
        self.assertIn("validateLoaded", self.html)

    def test_space_add_respects_30_limit(self):
        self.assertIn("30 個まで", self.html)


class TestExtensionSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = (ROOT / "atelier_extension/virtual_designer/extension.py").read_text(encoding="utf-8")

    def test_save_svg_wraps_write(self):
        seg = self.src[self.src.index("def _save_svg"):]
        seg = seg[:seg.index("def _save_png")]
        self.assertIn("_write_file", seg)
        self.assertIn("QMessageBox.warning", seg.split("_write_file")[1])

    def test_save_png_checks_result(self):
        seg = self.src[self.src.index("def _save_png"):]
        seg = seg[:1000]
        self.assertIn("_write_file(path, lambda out: img.save(", seg)   # 書けたかを見て、だめなら OSError を上げる

    def test_load_cores_checks_all_and_cleans_modules(self):
        self.assertIn("sys.modules.pop", self.src)
        for name in ("vd_common.py", "item_core.py", "space_core.py"):
            self.assertIn(name, self.src[self.src.index("def load_cores"):self.src.index("def _combo")])

    def test_attach_idempotent_and_dialog_errors_notified(self):
        seg = self.src[self.src.index("def attach"):]
        self.assertIn("getattr(window", seg)
        self.assertIn("QMessageBox.warning", self.src[self.src.index("def _open_dialog"):])

    def test_rebuild_list_preserves_row(self):
        seg = self.src[self.src.index("def _rebuild_list"):]
        seg = seg[:seg.index("def _load_editor")]
        self.assertNotIn("setCurrentRow(0)", seg)


class TestVersioning(unittest.TestCase):
    def test_version_matches_changelog_and_manifest(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        latest = re.search(r"## v(\d+\.\d+\.\d+)", changelog)
        self.assertIsNotNone(latest)
        self.assertEqual(version, latest.group(1))
        manifest = json.loads((ROOT / "atelier_extension/extension.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("version"), version)


if __name__ == "__main__":
    unittest.main()

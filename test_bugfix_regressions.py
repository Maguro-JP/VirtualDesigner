"""報告書（2026-12-02）の VirtualDesigner の回帰テスト。

B.  静的配信の絞り込み: 画面用ファイル以外（.git・ソース）は配信しない。
F-1. NaN / Infinity が検証を通らないこと（HTTP 経由でも 400）。
F-2. shade() の丸めが Python と JS で全色域一致すること。
G.  単体 SVG の縦横比が CATALOG の定義どおりであること（Python / JS 両方）。
"""

import http.client
import json
import math
import re
import shutil
import subprocess
import threading
import unittest
from http.server import ThreadingHTTPServer

import item_core as ic
import server
import space_core as sc
from vd_common import VDError, shade

# Python / JS 両実装で実際に使われる shade の係数（全 core + index.html）
SHADE_FACTORS = (0.6, 0.7, 0.72, 0.75, 0.78, 0.8, 0.82, 0.85, 0.86, 0.88,
                 0.9, 0.92, 0.93, 0.94, 0.95, 0.98, 1.08, 1.18, 1.2, 1.25, 1.3)


def placement(**kw):
    base = {"item": "chair", "x": 50, "y": 50, "scale": 1.0}
    base.update(kw)
    return base


class TestNonFinitePlacement(unittest.TestCase):
    """F-1: x / y / scale の NaN・Infinity は VDError で弾く。"""

    def test_nan_rejected(self):
        for key in ("x", "y", "scale"):
            with self.subTest(key=key):
                with self.assertRaises(VDError):
                    sc.validate_spec({"items": [placement(**{key: float("nan")})]})

    def test_infinity_rejected(self):
        for key in ("x", "y", "scale"):
            for value in (float("inf"), float("-inf")):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(VDError):
                        sc.validate_spec({"items": [placement(**{key: value})]})

    def test_finite_still_accepted(self):
        spec = sc.validate_spec({"items": [placement(x=0, y=100, scale=0.3)]})
        self.assertEqual(spec["items"][0]["x"], 0)


class ServerFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def raw_request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, data


class TestStaticServingRestricted(ServerFixture):
    """B: index.html 以外の静的ファイルは配信しない。"""

    def test_index_served(self):
        for path in ("/", "/index.html"):
            with self.subTest(path=path):
                status, data = self.raw_request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(b"VirtualDesigner", data)

    def test_repo_files_not_served(self):
        for path in ("/.git/config", "/server.py", "/space_core.py",
                     "/vd_common.py", "/README.md", "/test_server.py",
                     "/atelier_extension/virtual_designer/extension.py"):
            with self.subTest(path=path):
                status, _ = self.raw_request("GET", path)
                self.assertEqual(status, 404)

    def test_head_repo_file_not_served(self):
        status, _ = self.raw_request("HEAD", "/.git/config")
        self.assertEqual(status, 404)


class TestNonFiniteOverHttp(ServerFixture):
    """F-1: JSON の NaN / Infinity リテラルは 400（接続断にしない）。"""

    def _post_space(self, literal):
        body = ('{"items": [{"item": "chair", "x": %s, "y": 50, "scale": 1.0}]}'
                % literal)
        return self.raw_request("POST", "/api/space?format=svg", body)

    def test_nan_literal_is_400(self):
        status, data = self._post_space("NaN")
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(data))

    def test_infinity_literal_is_400(self):
        for literal in ("Infinity", "-Infinity"):
            with self.subTest(literal=literal):
                status, data = self._post_space(literal)
                self.assertEqual(status, 400)
                self.assertIn("error", json.loads(data))

    def test_validate_endpoint_nan_is_400(self):
        body = '{"items": [{"item": "chair", "x": 50, "y": 50, "scale": NaN}]}'
        status, _ = self.raw_request("POST", "/api/validate?target=space", body)
        self.assertEqual(status, 400)


def _extract_js_function(html, name):
    """index.html から `function name(...) { ... }` のソースを取り出す。"""
    m = re.search(r"function %s\([^)]*\) \{" % re.escape(name), html)
    if m is None:
        return None
    depth = 0
    for i in range(m.end() - 1, len(html)):
        if html[i] == "{":
            depth += 1
        elif html[i] == "}":
            depth -= 1
            if depth == 0:
                return html[m.start():i + 1]
    return None


@unittest.skipUnless(shutil.which("node"), "node が無いため JS 照合を省略")
class TestShadeParity(unittest.TestCase):
    """F-2: JS の shade が Python（銀行丸め）と全チャンネル値で一致する。"""

    def test_shade_matches_python_everywhere(self):
        with open("index.html", encoding="utf-8") as fh:
            html = fh.read()
        sources = []
        for name in ("roundHalfEven", "shade"):
            src = _extract_js_function(html, name)
            if src is not None:
                sources.append(src)
        self.assertTrue(any("function shade" in s for s in sources),
                        "index.html に shade が見つからない")
        script = "\n".join(sources) + """
const factors = %s;
const out = [];
for (const f of factors) {
  for (let v = 0; v < 256; v++) {
    const hex = "#" + [v, v, v].map(x => x.toString(16).padStart(2, "0")).join("");
    out.push(shade(hex, f));
  }
}
console.log(JSON.stringify(out));
""" % json.dumps(list(SHADE_FACTORS))
        proc = subprocess.run(["node", "-e", script], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        js_results = json.loads(proc.stdout)
        expected = []
        for f in SHADE_FACTORS:
            for v in range(256):
                gray = "#{:02x}{:02x}{:02x}".format(v, v, v)
                expected.append(shade(gray, f))
        self.assertEqual(js_results, expected)


ITEM_SCALE_RE = re.compile(r'translate\(256 424\) scale\(([-\d.]+) ([-\d.]+)\)')


def _item_ratio_and_size(svg_text):
    """単体 SVG の item_group の scale から（縦横比, 幅, 高さ）を返す。"""
    m = ITEM_SCALE_RE.search(svg_text)
    if m is None:
        raise AssertionError("item_group の scale が見つからない")
    sx, sy = float(m.group(1)), float(m.group(2))
    return sx / sy, sx * 100, sy * 100


class TestItemAspectRatio(unittest.TestCase):
    """G: 道具モードの単体 SVG は CATALOG の縦横比を保ち、上限にも収まる。"""

    def test_python_ratio_matches_catalog(self):
        for item in ic.ITEMS:
            with self.subTest(item=item):
                _, _, def_w, def_h = ic.CATALOG[item]
                ratio, w, h = _item_ratio_and_size(ic.build_svg({"item": item}))
                self.assertAlmostEqual(ratio, def_w / def_h, delta=0.02)
                self.assertLessEqual(w, 360.01)
                self.assertLessEqual(h, 380.01)


def _extract_js_const(html, name):
    """index.html から `const name = { ... }` のソースを取り出す。"""
    m = re.search(r"const %s = \{" % re.escape(name), html)
    if m is None:
        return None
    depth = 0
    for i in range(m.end() - 1, len(html)):
        if html[i] == "{":
            depth += 1
        elif html[i] == "}":
            depth -= 1
            if depth == 0:
                return html[m.start():i + 1] + ";"
    return None


@unittest.skipUnless(shutil.which("node"), "node が無いため JS 照合を省略")
class TestItemAspectRatioJs(unittest.TestCase):
    """G: JS 版 buildItemSvg も CATALOG の縦横比を保つこと。"""

    def test_js_ratio_matches_catalog(self):
        with open("index.html", encoding="utf-8") as fh:
            html = fh.read()
        sources = []
        for name in ("ITEM_CATALOG", "ITEM_DRAWERS"):
            src = _extract_js_const(html, name)
            self.assertIsNotNone(src, f"index.html に {name} が見つからない")
            sources.append(src)
        for name in ("num", "escapeXml", "roundHalfEven", "shade", "bgElements",
                     "itemDecoration", "drawItem", "itemGroup", "buildItemSvg"):
            src = _extract_js_function(html, name)
            self.assertIsNotNone(src, f"index.html に {name} が見つからない")
            sources.append(src)
        script = "\n".join(sources) + """
const spec = { format: "virtualdesigner.item.v1", name: "", item: "chair",
  main: "#b07a45", accent: "#7c4a21", decoration: "none",
  background: "#ffffff", background2: "#dddddd",
  bg_style: "solid", bg_pattern: "dots", size: 512 };
const out = {};
for (const key of Object.keys(ITEM_CATALOG)) {
  out[key] = buildItemSvg(Object.assign({}, spec, { item: key }));
}
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        js_svgs = json.loads(proc.stdout)
        self.assertEqual(set(js_svgs), set(ic.ITEMS))
        for item in ic.ITEMS:
            with self.subTest(item=item):
                _, _, def_w, def_h = ic.CATALOG[item]
                ratio, w, h = _item_ratio_and_size(js_svgs[item])
                self.assertAlmostEqual(ratio, def_w / def_h, delta=0.02)
                self.assertLessEqual(w, 360.01)
                self.assertLessEqual(h, 380.01)


if __name__ == "__main__":
    unittest.main()

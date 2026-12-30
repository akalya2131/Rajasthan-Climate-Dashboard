import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS_FILE = ROOT / "app" / "static" / "css" / "rajasthan-3d-map.css"
JS_FILE = ROOT / "app" / "static" / "js" / "rajasthan-3d-map.js"
PREVIEW_FILE = ROOT / "app" / "static" / "preview" / "rajasthan-3d-map.html"
HOME_TEMPLATE = ROOT / "app" / "templates" / "home.html"


class Rajasthan3DMapStage2Tests(unittest.TestCase):
    def test_stage2_files_exist(self):
        self.assertTrue(CSS_FILE.is_file())
        self.assertTrue(JS_FILE.is_file())
        self.assertTrue(PREVIEW_FILE.is_file())

    def test_js_module_enforces_scroll_safety_lazy_load_and_fallbacks(self):
        js = JS_FILE.read_text(encoding="utf-8")
        self.assertIn('"/static/data/rajasthan_41_districts.geojson"', js)
        self.assertIn("controls.enableZoom = false", js)
        self.assertIn("isWebGLAvailable()", js)
        self.assertIn("prefers-reduced-motion: reduce", js)
        self.assertIn("shape.holes.push", js)
        self.assertIn("lazyLoad", js)
        self.assertIn("temperature", js)
        self.assertIn("precipitation", js)

    def test_preview_contains_pinned_cdn_controls_and_links(self):
        html = PREVIEW_FILE.read_text(encoding="utf-8")
        self.assertIn("three@0.170.0", html)
        self.assertIn('href="/overview/?category=temperature"', html)
        self.assertIn('href="/overview/?category=precipitation"', html)
        self.assertIn('data-r3d-action="zoom-in"', html)
        self.assertIn('data-r3d-action="zoom-out"', html)
        self.assertIn('data-r3d-action="reset"', html)
        self.assertIn("r3d-fallback", html)

    def test_css_supports_responsive_and_reduced_motion(self):
        css = CSS_FILE.read_text(encoding="utf-8")
        self.assertIn("@media (max-width: 1020px)", css)
        self.assertIn("@media (max-width: 600px)", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn("touch-action: pan-y", css)

    def test_home_template_reuses_stage2_assets_without_preview_ui(self):
        home_html = HOME_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("css/rajasthan-3d-map.css", home_html)
        self.assertIn("js/rajasthan-3d-map.js", home_html)
        self.assertIn("three@0.170.0", home_html)
        self.assertNotIn("preview-stats", home_html)
        self.assertNotIn("preview-banner", home_html)


if __name__ == "__main__":
    unittest.main()

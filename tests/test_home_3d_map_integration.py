import unittest

from app import create_app


class Home3DMapIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app({"TESTING": True})
        cls.client = cls.app.test_client()

    def test_homepage_renders_3d_section_between_about_and_explore(self):
        response = self.client.get("/")
        self.assertEqual(200, response.status_code)
        html = response.get_data(as_text=True)

        about_idx = html.index('id="about"')
        map_idx = html.index('id="rajasthan-3d-map"')
        explore_idx = html.index('id="explore"')

        self.assertLess(about_idx, map_idx)
        self.assertLess(map_idx, explore_idx)

        # Ensure existing homepage sections remain intact
        self.assertIn('class="hero-video-composition"', html)
        self.assertIn('class="about-section"', html)
        self.assertIn('class="explore-section"', html)
        self.assertIn('class="climate-grid"', html)
        self.assertIn('class="site-header"', html)

    def test_homepage_3d_section_has_both_links_controls_and_lazy_geojson(self):
        html = self.client.get("/").get_data(as_text=True)
        map_start = html.index('id="rajasthan-3d-map"')
        explore_start = html.index('id="explore"')
        section_html = html[map_start:explore_start]

        temp_pos = section_html.index('href="/overview/?category=temperature"')
        canvas_pos = section_html.index('class="r3d-canvas-wrap"')
        precip_pos = section_html.index('href="/overview/?category=precipitation"')

        # Left = Temperature, Center = 3D Map, Right = Precipitation
        self.assertLess(temp_pos, canvas_pos)
        self.assertLess(canvas_pos, precip_pos)

        self.assertIn('data-geojson-url="/static/data/rajasthan_41_districts.geojson"', section_html)
        self.assertIn('data-lazy-load="true"', section_html)
        self.assertIn('data-r3d-action="zoom-in"', section_html)
        self.assertIn('data-r3d-action="zoom-out"', section_html)
        self.assertIn('data-r3d-action="reset"', section_html)
        self.assertIn("r3d-connectors", section_html)
        self.assertIn("r3d-fallback", section_html)

        # No preview-only banner or telemetry on homepage
        self.assertNotIn("preview-banner", html)
        self.assertNotIn("preview-stats", html)
        self.assertNotIn("__RAJASTHAN_3D_STATS__", html)

    def test_homepage_loads_pinned_threejs_and_reuses_stage2_assets(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js", html)
        self.assertIn("https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/", html)
        self.assertIn('/static/css/rajasthan-3d-map.css', html)
        self.assertIn('<script type="module" src="/static/js/rajasthan-3d-map.js"></script>', html)

    def test_standalone_preview_and_static_geojson_are_served(self):
        preview = self.client.get("/static/preview/rajasthan-3d-map.html")
        self.assertEqual(200, preview.status_code)
        self.assertIn("Stage 2 Standalone Preview", preview.get_data(as_text=True))

        geojson = self.client.get("/static/data/rajasthan_41_districts.geojson")
        self.assertEqual(200, geojson.status_code)
        self.assertIn(b'"district_count":41', geojson.data)
        geojson.close()
        preview.close()


if __name__ == "__main__":
    unittest.main()

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class OverviewMapAssetTests(unittest.TestCase):
    def test_map_script_enables_navigation_and_synced_selection(self):
        source = (ROOT / "app" / "static" / "js" / "overview_map.js").read_text(encoding="utf-8")
        for required in ("scrollWheelZoom: true", "doubleClickZoom: true", "dragging: true", "touchZoom: true", "maxZoom: 10", "setMaxBounds", "maxBoundsViscosity", "ResizeObserver", "district_name", "regionFilter", "clearSelection", "map.fitBounds(rajasthanBounds, { padding: [18, 18], animate: false })", '.bindTooltip(district, { sticky: true, direction: "top" })', "exteriorBoundaryLines", "fillColor: \"#b9dcf1\"", "fillColor: \"#e98b2a\""):
            self.assertIn(required, source)
        self.assertIn("attributionControl: false", source)
        self.assertNotIn("Rajasthan district boundary source: supplied shapefile", source)
        self.assertNotIn("leafletjs.com", source)
        self.assertNotIn("L.tileLayer", source)
        self.assertNotIn("openstreetmap.org", source)
        self.assertNotIn("map.whenReady(() => requestAnimationFrame(fitRajasthan))", source)

    def test_map_css_contains_map_with_compact_attribution(self):
        source = (ROOT / "app" / "static" / "css" / "dashboard.css").read_text(encoding="utf-8")
        for required in ("#district-map", "overflow: hidden", "width: 100%", "contain: layout paint", ".district-label", ".leaflet-control-attribution", ".leaflet-bottom.leaflet-right"):
            self.assertIn(required, source)


if __name__ == "__main__":
    unittest.main()
